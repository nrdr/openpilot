import math
import numpy as np
import time
import wave
from threading import Lock


from openpilot.cereal import log, messaging, custom
from openpilot.common.basedir import BASEDIR
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import Ratekeeper
from openpilot.common.swaglog import cloudlog

from openpilot.system import micd
from openpilot.system.audio import open_audio_stream
from openpilot.common.hardware import HARDWARE

from openpilot.sunnypilot.selfdrive.ui.quiet_mode import QuietMode
from openpilot.nrdr.ui.engagement_sounds import june_engagement_files, june_engagement_volume

SAMPLE_RATE = 48000
SAMPLE_BUFFER = 4096 # (approx 100ms)
MAX_VOLUME = 1.0
MIN_VOLUME = 0.1
ALERT_RAMP_TIME = 4 # seconds to ramp to max volume for immediate warnings
SELFDRIVE_STATE_TIMEOUT = 5 # 5 seconds
FILTER_DT = 1. / (micd.SAMPLE_RATE / micd.FFT_SAMPLES)

AMBIENT_DB = 26 # Default calibration, including mici (Comma Four).
DB_SCALE = 30 # AMBIENT_DB + DB_SCALE is where MAX_VOLUME is applied

VOLUME_BASE = 20
if HARDWARE.get_device_type() == "tici":  # Comma Three: legacy Ford-branch curve.
  AMBIENT_DB = 24
elif HARDWARE.get_device_type() == "tizi":  # Comma 3X: same calibration on Ford and Lexus.
  AMBIENT_DB = 30
  VOLUME_BASE = 10

AudibleAlert = log.SelfdriveState.AudibleAlert
AudibleAlertSP = custom.SelfdriveStateSP.AudibleAlert


sound_list_sp: dict[int, tuple[str, int | None, float]] = {
  # AudibleAlertSP, file name, play count (none for infinite)
  AudibleAlertSP.promptSingleLow: ("prompt_single_low.wav", 1, MAX_VOLUME),
  AudibleAlertSP.promptSingleHigh: ("prompt_single_high.wav", 1, MAX_VOLUME),
}

sound_list: dict[int, tuple[str, int | None, float]] = {
  # AudibleAlert, file name, play count (none for infinite)
  AudibleAlert.engage: ("engage.wav", 1, MAX_VOLUME),
  AudibleAlert.disengage: ("disengage.wav", 1, MAX_VOLUME),
  AudibleAlert.refuse: ("refuse.wav", 1, MAX_VOLUME),

  # Restore the legacy one-shot chime used by green-light/lead-departure reminders.
  AudibleAlert.prompt: ("prompt.wav", 1, MAX_VOLUME),
  AudibleAlert.promptRepeat: ("warning.wav", None, MAX_VOLUME),
  AudibleAlert.promptDistracted: ("dm_warning.wav", None, MAX_VOLUME),

  AudibleAlert.preAlert: ("pre_alert.wav", 1, MAX_VOLUME),

  AudibleAlert.warningSoft: ("critical.wav", None, MAX_VOLUME),
  AudibleAlert.warningImmediateSystem: ("critical.wav", None, MAX_VOLUME),
  AudibleAlert.warningImmediateUser: ("dm_critical.wav", None, MAX_VOLUME),

  **sound_list_sp,
}

# sunnypilot: immediate warnings ramp up in volume, without upstream's switch to a max sound
RAMP_ALERTS = (AudibleAlert.warningImmediateSystem, AudibleAlert.warningImmediateUser)


def check_selfdrive_timeout_alert(sm):
  ss_missing = time.monotonic() - sm.recv_time['selfdriveState']

  if ss_missing > SELFDRIVE_STATE_TIMEOUT:
    if (sm['selfdriveState'].enabled or sm['selfdriveStateSP'].mads.enabled) and (ss_missing - SELFDRIVE_STATE_TIMEOUT) < 10:
      return True

  return False


class Soundd(QuietMode):
  def __init__(self, ready_event=None):
    super().__init__()

    self.load_sounds()
    self.load_june_engagement_sounds()
    self.sound_lock = Lock()
    self.active_sound = None
    self.chime_volume = None
    self.ready_event = ready_event

    self.current_alert = AudibleAlert.none
    self.current_volume = MIN_VOLUME
    self.current_sound_frame = 0

    self.ramp_start_volume = MIN_VOLUME
    self.ramp_start_time = 0.

    self.selfdrive_timeout_alert = False
    self.pending_stop = False

    self.spl_filter_weighted = FirstOrderFilter(0, 2.5, FILTER_DT, initialized=False)

  def load_sounds(self):
    self.loaded_sounds: dict[int, np.ndarray] = {}

    # Load all sounds
    for sound in sound_list:
      filename, _, _ = sound_list[sound]

      with wave.open(BASEDIR + "/openpilot/selfdrive/assets/sounds/" + filename, 'r') as wavefile:
        assert wavefile.getnchannels() == 1
        assert wavefile.getsampwidth() == 2
        assert wavefile.getframerate() == SAMPLE_RATE

        length = wavefile.getnframes()
        self.loaded_sounds[sound] = np.frombuffer(wavefile.readframes(length), dtype=np.int16).astype(np.float32) / (2**16/2)

  def load_june_engagement_sounds(self):
    self.june_engagement_sounds: dict[int, np.ndarray] = {}
    for name, filename in june_engagement_files(HARDWARE.get_device_type()).items():
      # A missing optional pack must never prevent the normal alert service starting.
      try:
        with wave.open(BASEDIR + "/openpilot/selfdrive/assets/sounds/nrdr_june_2026/" + filename, 'rb') as audio:
          if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, SAMPLE_RATE) or not audio.getnframes():
            raise ValueError(f"Invalid engagement sound format: {filename}")
          data = audio.readframes(audio.getnframes())
          if len(data) != audio.getnframes() * 2:
            raise ValueError(f"Truncated engagement sound: {filename}")
          self.june_engagement_sounds[getattr(AudibleAlert, name)] = np.frombuffer(data, dtype=np.int16).astype(np.float32) / (2**16/2)
      except (OSError, EOFError, ValueError, wave.Error):
        cloudlog.exception(f"June engagement sound unavailable; using current sound: {filename}")

  def get_sound_data(self, frames):
    with self.sound_lock:
      return self._get_sound_data(frames)

  def _get_sound_data(self, frames): # get "frames" worth of data from the current alert sound, looping when required

    ret = np.zeros(frames, dtype=np.float32)

    if self.should_play_sound(self.current_alert):
      num_loops = sound_list[self.current_alert][1]
      sound_data = self.active_sound if self.active_sound is not None else self.loaded_sounds[self.current_alert]
      written_frames = 0

      current_sound_frame = self.current_sound_frame % len(sound_data)
      loops = self.current_sound_frame // len(sound_data)

      while written_frames < frames and (num_loops is None or loops < num_loops):
        available_frames = sound_data.shape[0] - current_sound_frame
        frames_to_write = min(available_frames, frames - written_frames)
        ret[written_frames:written_frames+frames_to_write] = sound_data[current_sound_frame:current_sound_frame+frames_to_write]
        written_frames += frames_to_write
        self.current_sound_frame += frames_to_write
        current_sound_frame = self.current_sound_frame % len(sound_data)
        loops = self.current_sound_frame // len(sound_data)
        if self.pending_stop and current_sound_frame == 0:
          self.current_alert = AudibleAlert.none
          self.pending_stop = False
          break

    return ret * (self.current_volume if self.chime_volume is None else self.chime_volume)

  def callback(self, data_out: np.ndarray, frames: int, time, status) -> None:
    if status:
      cloudlog.warning(f"soundd stream over/underflow: {status}")
    data_out[:frames, 0] = self.get_sound_data(frames)

  def update_alert(self, new_alert):
    # Read outside the audio lock, only when starting an eligible chime. The choice
    # and gain are then latched for its full duration, not switched mid-recording.
    use_june = (new_alert != self.current_alert and new_alert in self.june_engagement_sounds and
                self.params.get("NrdrEngagementSoundPack") == 1)
    with self.sound_lock:
      self._update_alert(new_alert, use_june)

  def _update_alert(self, new_alert, use_june):
    current_alert_played_once = self.current_alert == AudibleAlert.none or self.current_sound_frame >= len(self.active_sound)
    # let looping sounds finish the current loop instead of cutting off mid tone
    if new_alert == AudibleAlert.none and self.current_alert != AudibleAlert.none and sound_list[self.current_alert][1] is None:
      if current_alert_played_once:
        self.pending_stop = True
      else:
        self.current_alert = AudibleAlert.none
        self.current_sound_frame = 0
      return
    self.pending_stop = False
    if self.current_alert != new_alert and (new_alert != AudibleAlert.none or current_alert_played_once):
      if new_alert in RAMP_ALERTS:
        self.ramp_start_volume = self.current_volume
        self.ramp_start_time = time.monotonic()
      self.active_sound = self.june_engagement_sounds[new_alert] if use_june else self.loaded_sounds.get(new_alert)
      self.chime_volume = None
      if use_june:
        self.chime_volume = (june_engagement_volume(float(self.spl_filter_weighted.x), HARDWARE.get_device_type())
                             if self.spl_filter_weighted.initialized else self.current_volume)
      self.current_alert = new_alert
      self.current_sound_frame = 0

  def get_audible_alert(self, sm):
    if sm.updated['selfdriveState']:
      self.selfdrive_timeout_alert = False
      new_alert = sm['selfdriveState'].alertSound.raw
      self.update_alert(new_alert)
    elif check_selfdrive_timeout_alert(sm):
      self.update_alert(AudibleAlert.warningImmediateSystem)
      self.selfdrive_timeout_alert = True
    elif self.selfdrive_timeout_alert:
      self.update_alert(AudibleAlert.none)
      self.selfdrive_timeout_alert = False

  def calculate_volume(self, weighted_db):
    volume = ((weighted_db - AMBIENT_DB) / DB_SCALE) * (MAX_VOLUME - MIN_VOLUME) + MIN_VOLUME
    return math.pow(VOLUME_BASE, (np.clip(volume, MIN_VOLUME, MAX_VOLUME) - 1))

  def get_stream(self, sd):
    return open_audio_stream(
      sd,
      lambda callback: sd.OutputStream(channels=1, samplerate=SAMPLE_RATE, callback=callback, blocksize=SAMPLE_BUFFER),
      self.callback,
      "soundd",
    )

  def soundd_thread(self):
    # sounddevice must be imported after forking processes
    import sounddevice as sd
    micd.patch_sounddevice(sd)

    sm = messaging.SubMaster(['selfdriveState', 'selfdriveStateSP', 'soundPressure'])

    with self.get_stream(sd) as stream:
      if self.ready_event is not None:
        self.ready_event.set()
      rk = Ratekeeper(20)

      cloudlog.info(f"soundd stream started: {stream.samplerate=} {stream.channels=} {stream.dtype=} {stream.device=}, {stream.blocksize=}")
      while True:
        sm.update(0)

        self.load_param()

        # Freeze both the filter and gain during alerts, as in nrdr-bp-6.0,
        # so our own speaker cannot raise the next alert's automatic volume.
        if sm.updated['soundPressure'] and self.current_alert == AudibleAlert.none:
          self.spl_filter_weighted.update(sm["soundPressure"].soundPressureWeightedDb)
          self.current_volume = self.calculate_volume(float(self.spl_filter_weighted.x))

        self.get_audible_alert(sm)

        # Ramp up immediate warning sounds over 4s
        if self.current_alert in RAMP_ALERTS:
          elapsed = time.monotonic() - self.ramp_start_time
          ramp_vol = float(np.interp(elapsed, [0, ALERT_RAMP_TIME], [self.ramp_start_volume, MAX_VOLUME]))
          self.current_volume = max(self.current_volume, ramp_vol)

        rk.keep_time()

        if not stream.active:
          raise RuntimeError("soundd audio stream became inactive")


def main(ready_event=None):
  if ready_event is not None:
    ready_event.clear()
  try:
    s = Soundd(ready_event)
    s.soundd_thread()
  finally:
    if ready_event is not None:
      ready_event.clear()


if __name__ == "__main__":
  main()
