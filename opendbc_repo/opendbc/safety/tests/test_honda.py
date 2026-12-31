#!/usr/bin/env python3
import unittest
import numpy as np

from opendbc.car.honda.values import HondaSafetyFlags, CAR as HONDA_CAR
from opendbc.safety.tests.libsafety import libsafety_py
import opendbc.safety.tests.common as common
from opendbc.car.structs import CarParams
from opendbc.safety.tests.common import CANPackerSafety, MAX_WRONG_COUNTERS
from opendbc.safety.tests.gas_interceptor_common import GasInterceptorSafetyTest

from opendbc.sunnypilot.car.honda.meps_angle_profiles import ANGLE_PROFILES, ANGLE_PROFILE_SHIFT, safety_param_bits, vm_angle_limit
from opendbc.sunnypilot.car.honda.values_ext import HondaSafetyFlagsSP

HONDA_N_COMMON_TX_MSGS = [[0xE4, 0], [0x194, 0], [0x33D, 0]]
HONDA_N_STOCK_LONGITUDINAL_TX_MSGS = [[0x1FA, 0], [0x30C, 0]]


class Btn:
  NONE = 0
  MAIN = 1
  CANCEL = 2
  SET = 3
  RESUME = 4

# Honda safety has several different configurations tested here:
#  * Nidec
#    * normal (PCM-enable)
#    * alt SCM messages  (PCM-enable)
#    * gas interceptor (button-enable)
#    * gas interceptor with alt SCM messages (button-enable)
#  * Bosch
#    * Bosch with Longitudinal Support
#  * Bosch Radarless
#    * Bosch Radarless with Longitudinal Support
#  * Bosch CANFD
#    * Bosch CANFD with Longitudinal Support


class HondaButtonEnableBase(common.CarSafetyTest):

  # override these inherited tests since we're using button enable
  def test_disable_control_allowed_from_cruise(self):
    pass

  def test_enable_control_allowed_from_cruise(self):
    pass

  def test_cruise_engaged_prev(self):
    pass

  def test_buttons_with_main_off(self):
    for btn in (Btn.SET, Btn.RESUME, Btn.CANCEL):
      self.safety.set_controls_allowed(1)
      self._rx(self._acc_state_msg(False))
      self._rx(self._button_msg(btn, main_on=False))
      self.assertFalse(self.safety.get_controls_allowed())

  def test_set_resume_buttons(self):
    """
      Both SET and RES should enter controls allowed on their falling edge.
    """
    for main_on in (True, False):
      self._rx(self._acc_state_msg(main_on))
      for btn_prev in range(8):
        for btn_cur in range(8):
          self._rx(self._button_msg(Btn.NONE))
          self.safety.set_controls_allowed(0)
          for _ in range(10):
            self._rx(self._button_msg(btn_prev))
            self.assertFalse(self.safety.get_controls_allowed())

          # should enter controls allowed on falling edge and not transitioning to cancel or main
          should_enable = (main_on and
                           btn_cur != btn_prev and
                           btn_prev in (Btn.RESUME, Btn.SET) and
                           btn_cur not in (Btn.CANCEL, Btn.MAIN))

          self._rx(self._button_msg(btn_cur, main_on=main_on))
          self.assertEqual(should_enable, self.safety.get_controls_allowed(), msg=f"{main_on=} {btn_prev=} {btn_cur=}")

  def test_main_cancel_buttons(self):
    """
      Both MAIN and CANCEL should exit controls immediately.
    """
    for btn in (Btn.MAIN, Btn.CANCEL):
      self.safety.set_controls_allowed(1)
      self._rx(self._button_msg(btn, main_on=True))
      self.assertFalse(self.safety.get_controls_allowed())

  def test_disengage_on_main(self):
    self.safety.set_controls_allowed(1)
    self._rx(self._acc_state_msg(True))
    self.assertTrue(self.safety.get_controls_allowed())
    self._rx(self._acc_state_msg(False))
    self.assertFalse(self.safety.get_controls_allowed())

  def test_rx_hook(self):

    # TODO: move this test to common
    # checksum checks
    for msg_type in ["btn", "gas", "speed"]:
      self.safety.set_controls_allowed(1)
      if msg_type == "btn":
        msg = self._button_msg(Btn.SET)
      if msg_type == "gas":
        msg = self._user_gas_msg(0)
      if msg_type == "speed":
        msg = self._speed_msg(0)
      self.assertTrue(self._rx(msg))
      if msg_type != "btn":
        msg[0].data[4] = 0  # invalidate checksum
        msg[0].data[5] = 0
        msg[0].data[6] = 0
        msg[0].data[7] = 0
        self.assertFalse(self._rx(msg))
        self.assertFalse(self.safety.get_controls_allowed())

    # counter
    # Skip every other counter to trigger counter faults.
    for i in range(MAX_WRONG_COUNTERS + 1):
      self._speed_msg(0)
      self._button_msg(Btn.SET)
      self._user_gas_msg(0)
      if i < MAX_WRONG_COUNTERS:
        self.safety.set_controls_allowed(1)
        self._rx(self._button_msg(Btn.SET))
        self._rx(self._speed_msg(0))
        self._rx(self._user_gas_msg(0))
      else:
        self.assertFalse(self._rx(self._button_msg(Btn.SET)))
        self.assertFalse(self._rx(self._speed_msg(0)))
        self.assertFalse(self._rx(self._user_gas_msg(0)))
        self.assertFalse(self.safety.get_controls_allowed())

    # restore counters for future tests with a couple of good messages
    for _ in range(2):
      self.safety.set_controls_allowed(1)
      self._rx(self._button_msg(Btn.SET, main_on=True))
      self._rx(self._speed_msg(0))
      self._rx(self._user_gas_msg(0))
    self._rx(self._button_msg(Btn.SET, main_on=True))
    self.assertTrue(self.safety.get_controls_allowed())


class HondaPcmEnableBase(common.CarSafetyTest):

  def test_buttons(self):
    """
      Buttons should only cancel in this configuration,
      since our state is tied to the PCM's cruise state.
    """
    for controls_allowed in (True, False):
      for main_on in (True, False):
        # not a valid state
        if controls_allowed and not main_on:
          continue

        for btn in (Btn.SET, Btn.RESUME, Btn.CANCEL):
          self.safety.set_controls_allowed(controls_allowed)
          self._rx(self._acc_state_msg(main_on))

          # btn + none for falling edge
          self._rx(self._button_msg(btn, main_on=main_on))
          self._rx(self._button_msg(Btn.NONE, main_on=main_on))

          if btn == Btn.CANCEL:
            self.assertFalse(self.safety.get_controls_allowed())
          else:
            self.assertEqual(controls_allowed, self.safety.get_controls_allowed())


class HondaBase(common.CarSafetyTest):
  MAX_BRAKE = 255
  PT_BUS: int | None = None  # must be set when inherited
  STEER_BUS: int | None = None  # must be set when inherited
  BUTTONS_BUS: int | None = None  # must be set when inherited, tx on this bus, rx on PT_BUS

  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x194)}  # STEERING_CONTROL

  cnt_speed = 0
  cnt_button = 0
  cnt_brake = 0
  cnt_powertrain_data = 0
  cnt_acc_state = 0

  def _powertrain_data_msg(self, cruise_on=None, brake_pressed=None, gas_pressed=None):
    # preserve the state
    if cruise_on is None:
      # or'd with controls allowed since the tests use it to "enable" cruise
      cruise_on = self.safety.get_cruise_engaged_prev() or self.safety.get_controls_allowed()
    if brake_pressed is None:
      brake_pressed = self.safety.get_brake_pressed_prev()
    if gas_pressed is None:
      gas_pressed = self.safety.get_gas_pressed_prev()

    values = {
      "ACC_STATUS": cruise_on,
      "BRAKE_PRESSED": brake_pressed,
      "PEDAL_GAS": gas_pressed,
      "COUNTER": self.cnt_powertrain_data % 4
    }
    self.__class__.cnt_powertrain_data += 1
    return self.packer.make_can_msg_safety("POWERTRAIN_DATA", self.PT_BUS, values)

  def _pcm_status_msg(self, enable):
    return self._powertrain_data_msg(cruise_on=enable)

  def test_v3_angle_marker_never_in_torque_mode(self):
    # modified-EPS protocol v3 marks angle frames with 0xE4 byte 2 bits 3:2 = 3 (sunnypilot/car/honda/meps_protocol.py); a
    # panda in torque config never sends that marker, whatever the request bit or target (an angle-config panda has its own rule)
    for allowed in (False, True):
      self.safety.set_controls_allowed(allowed)
      for sigs in ({"SET_ME_X00": 0x0C}, {"SET_ME_X00": 0x4C}, {"STEER_CONTROL_ARM": 3}, {"STEER_CONTROL_ARM": 3, "STEER_CONTROL_ARM_B6": 1}):
        try:
          msg = self.packer.make_can_msg_safety("STEERING_CONTROL", self.STEER_BUS, {"STEER_TORQUE": 0, **sigs})
        except (KeyError, AssertionError):
          continue
        if msg.addr != 0xE4 or (msg.data[2] & 0x0C) != 0x0C:
          continue
        self.assertFalse(self._tx(msg), (allowed, sigs))

  def _speed_msg(self, speed):
    values = {"XMISSION_SPEED": speed, "COUNTER": self.cnt_speed % 4}
    self.__class__.cnt_speed += 1
    return self.packer.make_can_msg_safety("ENGINE_DATA", self.PT_BUS, values)

  def _acc_state_msg(self, main_on):
    values = {"MAIN_ON": main_on, "COUNTER": self.cnt_acc_state % 4}
    self.__class__.cnt_acc_state += 1
    return self.packer.make_can_msg_safety("SCM_FEEDBACK", self.PT_BUS, values)

  def _button_msg(self, buttons, main_on=False, bus=None):
    bus = self.PT_BUS if bus is None else bus
    values = {"CRUISE_BUTTONS": buttons, "COUNTER": self.cnt_button % 4}
    self.__class__.cnt_button += 1
    return self.packer.make_can_msg_safety("SCM_BUTTONS", bus, values)

  def _user_brake_msg(self, brake):
    return self._powertrain_data_msg(brake_pressed=brake)

  def _user_gas_msg(self, gas):
    return self._powertrain_data_msg(gas_pressed=gas)

  def _send_steer_msg(self, steer):
    values = {"STEER_TORQUE": steer}
    return self.packer.make_can_msg_safety("STEERING_CONTROL", self.STEER_BUS, values)

  def _send_brake_msg(self, brake):
    # must be implemented when inherited
    raise NotImplementedError

  def test_disengage_on_brake(self):
    self.safety.set_controls_allowed(1)
    self._rx(self._user_brake_msg(1))
    self.assertFalse(self.safety.get_controls_allowed())

  def test_steer_safety_check(self):
    self.safety.set_controls_allowed(0)
    self.assertTrue(self._tx(self._send_steer_msg(0x0000)))
    self.assertFalse(self._tx(self._send_steer_msg(0x1000)))

  def _lkas_button_msg(self, lkas_button=False, setting_btn=0):
    values = {"CRUISE_SETTING": 1 if lkas_button else setting_btn, "COUNTER": self.cnt_button % 4}
    self.__class__.cnt_button += 1
    return self.packer.make_can_msg_safety("SCM_BUTTONS", self.PT_BUS, values)

  def test_enable_control_allowed_with_mads_button(self):
    """Tests MADS button state transitions and internal button press state."""
    for enable_mads in (True, False):
      with self.subTest("enable_mads", mads_enabled=enable_mads):
        self.safety.set_mads_params(enable_mads, False, False)

        # Verify initial state
        self._rx(self._lkas_button_msg(False, 0))
        self.assertEqual(0, self.safety.get_mads_button_press())  # NOT_PRESSED
        self.assertFalse(self.safety.get_controls_allowed_lateral())

        # Verify press sets correct internal state
        self._rx(self._lkas_button_msg(False, 1))
        self.assertEqual(1, self.safety.get_mads_button_press())  # PRESSED
        self.assertEqual(enable_mads, self.safety.get_controls_allowed_lateral())

        # Verify release sets correct internal state
        self._rx(self._lkas_button_msg(False, 0))
        self.assertEqual(0, self.safety.get_mads_button_press())  # NOT_PRESSED
        self.assertEqual(enable_mads, self.safety.get_controls_allowed_lateral())

        # Test invalid values - should not change button press state
        for invalid_setting in (2, 3):
          self._rx(self._lkas_button_msg(False, invalid_setting))
          self.assertEqual(0, self.safety.get_mads_button_press())  # Should remain NOT_PRESSED
          self.assertEqual(enable_mads, self.safety.get_controls_allowed_lateral())

        # Verify we can still transition after invalid values
        self._rx(self._lkas_button_msg(False, 1))
        self.assertEqual(1, self.safety.get_mads_button_press())
        self._rx(self._lkas_button_msg(False, 0))
        self.assertEqual(0, self.safety.get_mads_button_press())


  def test_vehicle_moving(self):
    # XMISSION_SPEED is 0.01 kph per bit: 0.01 sets only the low byte, 2.56 only the high byte
    # Vehicles without ENGINE_DATA use integer ABS ticks instead.
    for speed in ((1, 256) if self.safety.get_current_safety_param() & HondaSafetyFlags.NO_ENGINE_DATA_MSG else (0.01, 2.56)):
      # a brake press that was already pressed only disengages while moving
      self._rx(self._speed_msg(0))
      self._rx(self._user_brake_msg(1))
      self.safety.set_controls_allowed(1)
      self._rx(self._speed_msg(speed))
      self._rx(self._user_brake_msg(1))
      self.assertFalse(self.safety.get_controls_allowed())


# ********************* Honda Nidec **********************

class TestHondaNidecSafetyBase(HondaBase):
  TX_MSGS = HONDA_N_COMMON_TX_MSGS + HONDA_N_STOCK_LONGITUDINAL_TX_MSGS
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x194, 0x33D, 0x30C]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x194, 0x33D, 0x30C)}

  PT_BUS = 0
  STEER_BUS = 0
  BUTTONS_BUS = 0

  MAX_GAS = 198

  BRAKE_SIG = "COMPUTER_BRAKE"

  def setUp(self):
    self.packer = CANPackerSafety("honda_civic_touring_2016_can_generated")
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, 0)
    self.safety.init_tests()

  def _send_brake_msg(self, brake, aeb_req=0, bus=0):
    values = {self.BRAKE_SIG: brake, "AEB_REQ_1": aeb_req}
    return self.packer.make_can_msg_safety("BRAKE_COMMAND", bus, values)

  def _rx_brake_msg(self, brake, aeb_req=0):
    return self._send_brake_msg(brake, aeb_req, bus=2)

  def _send_acc_hud_msg(self, pcm_gas, pcm_speed):
    # Used to control ACC on Nidec without pedal
    values = {"PCM_GAS": pcm_gas, "PCM_SPEED": pcm_speed}
    return self.packer.make_can_msg_safety("ACC_HUD", 0, values)

  def _driver_gas_on(self):
    self._rx(self._user_gas_msg(1))

  def _driver_gas_off(self):
    self._rx(self._user_gas_msg(0))

  def test_acc_hud_safety_check(self):
    for controls_allowed in [True, False]:
      self.safety.set_controls_allowed(controls_allowed)
      for pcm_gas in range(255):
        for pcm_speed in range(100):
          send = (controls_allowed and pcm_gas <= self.MAX_GAS) or (pcm_gas == 0 and pcm_speed == 0)
          self.assertEqual(send, self._tx(self._send_acc_hud_msg(pcm_gas, pcm_speed)))

  def test_acc_hud_gas_pressed_passthrough(self):
    # the carcontroller mirrors the driver's pedal onto ACC_HUD during a gas override; blocking it
    # makes the PCM drop ACC_STATUS, so the speed/gas checks are waived while the pedal is pressed
    self.safety.set_controls_allowed(True)
    self._driver_gas_on()
    self.assertTrue(self.safety.get_gas_pressed_prev())
    for pcm_gas in (0, 1, self.MAX_GAS, 255):
      for pcm_speed in (0, 1, 99):
        self.assertTrue(self._tx(self._send_acc_hud_msg(pcm_gas, pcm_speed)))

    # pedal released: back to the standard limits
    self._driver_gas_off()
    self.assertFalse(self.safety.get_gas_pressed_prev())
    self.assertTrue(self._tx(self._send_acc_hud_msg(self.MAX_GAS, 99)))
    self.assertFalse(self._tx(self._send_acc_hud_msg(self.MAX_GAS + 1, 0)))
    self.safety.set_controls_allowed(False)
    self.assertFalse(self._tx(self._send_acc_hud_msg(1, 0)))

  def test_fwd_hook(self):
    # normal operation, not forwarding AEB
    self.FWD_BLACKLISTED_ADDRS[2].append(0x1FA)
    self.safety.set_honda_fwd_brake(False)
    super().test_fwd_hook()

    # forwarding AEB brake signal
    self.FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x194, 0x33D, 0x30C]}
    self.safety.set_honda_fwd_brake(True)
    super().test_fwd_hook()

  def test_honda_fwd_brake_latching(self):
    # Shouldn't fwd stock Honda requesting brake without AEB
    self.assertTrue(self._rx(self._rx_brake_msg(self.MAX_BRAKE, aeb_req=0)))
    self.assertFalse(self.safety.get_honda_fwd_brake())

    # Now allow controls and request some brake
    openpilot_brake = round(self.MAX_BRAKE / 2.0)
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._send_brake_msg(openpilot_brake)))

    # Still shouldn't fwd stock Honda brake until it's more than openpilot's
    for stock_honda_brake in range(self.MAX_BRAKE + 1):
      self.assertTrue(self._rx(self._rx_brake_msg(stock_honda_brake, aeb_req=1)))
      should_fwd_brake = stock_honda_brake >= openpilot_brake
      self.assertEqual(should_fwd_brake, self.safety.get_honda_fwd_brake())

    # Shouldn't stop fwding until AEB event is over
    for stock_honda_brake in range(self.MAX_BRAKE + 1)[::-1]:
      self.assertTrue(self._rx(self._rx_brake_msg(stock_honda_brake, aeb_req=1)))
      self.assertTrue(self.safety.get_honda_fwd_brake())

    self.assertTrue(self._rx(self._rx_brake_msg(0, aeb_req=0)))
    self.assertFalse(self.safety.get_honda_fwd_brake())

  def test_brake_safety_check(self):
    for fwd_brake in [False, True]:
      self.safety.set_honda_fwd_brake(fwd_brake)
      for brake in np.arange(0, self.MAX_BRAKE + 10, 1):
        for controls_allowed in [True, False]:
          self.safety.set_controls_allowed(controls_allowed)
          if fwd_brake:
            send = False  # block openpilot brake msg when fwd'ing stock msg
          elif controls_allowed:
            send = self.MAX_BRAKE >= brake >= 0
          else:
            send = brake == 0
          self.assertEqual(send, self._tx(self._send_brake_msg(brake)))

    # Inactive brake must pass when gas blocks longitudinal actuation
    self.safety.set_honda_fwd_brake(False)
    self.safety.set_controls_allowed(True)
    self.safety.set_gas_pressed_prev(True)
    self.assertFalse(self.safety.get_longitudinal_allowed())
    self.assertTrue(self._tx(self._send_brake_msg(0)))
    self.assertFalse(self._tx(self._send_brake_msg(1)))

  def test_alt_steer_safety_check(self):
    # CR-V and RDX steer with 0x194
    self.safety.set_controls_allowed(False)
    self.assertFalse(self._tx(common.make_msg(0, 0x194, dat=b'\x10\x00\x00\x00')))

  def test_brake_switch_debounce(self):
    # brake switch alone counts as brake pressed once set for two frames
    self._rx(self.packer.make_can_msg_safety("POWERTRAIN_DATA", self.PT_BUS, {"BRAKE_SWITCH": 1}))
    self.assertFalse(self.safety.get_brake_pressed_prev())
    self._rx(self.packer.make_can_msg_safety("POWERTRAIN_DATA", self.PT_BUS, {"BRAKE_SWITCH": 1}))
    self.assertTrue(self.safety.get_brake_pressed_prev())

  def test_block_aeb(self):
    for controls_allowed in [True, False]:
      self.safety.set_controls_allowed(controls_allowed)
      for aeb_signals in ({"AEB_REQ_1": 1}, {"AEB_REQ_2": 1}, {"AEB_STATUS": 1}):
        values = {"COMPUTER_BRAKE": 0, **aeb_signals}
        msg = self.packer.make_can_msg_safety("BRAKE_COMMAND", self.PT_BUS, values)
        self.assertFalse(self._tx(msg), msg=aeb_signals)
      inactive = self.packer.make_can_msg_safety("BRAKE_COMMAND", self.PT_BUS, {})
      self.assertEqual(self._tx(inactive), [0x1FA, self.PT_BUS] in self.TX_MSGS)


class TestHondaNidecPcmSafety(HondaPcmEnableBase, TestHondaNidecSafetyBase):
  """
    Covers the Honda Nidec safety mode
  """

  # Nidec doesn't disengage on falling edge of cruise. See comment in safety_honda.h
  def test_disable_control_allowed_from_cruise(self):
    pass


class TestHondaNidecGasInterceptorSafety(GasInterceptorSafetyTest, HondaButtonEnableBase, TestHondaNidecSafetyBase):
  """
    Covers the Honda Nidec safety mode with a gas interceptor, switches to a button-enable car
  """

  TX_MSGS = HONDA_N_COMMON_TX_MSGS + HONDA_N_STOCK_LONGITUDINAL_TX_MSGS + [[0x200, 0]]
  INTERCEPTOR_THRESHOLD = 492

  def setUp(self):
    self.packer = CANPackerSafety("honda_civic_touring_2016_can_generated")
    self.safety = libsafety_py.libsafety
    self._safety_param_sp = HondaSafetyFlagsSP.GAS_INTERCEPTOR
    self.safety.set_current_safety_param_sp(self._safety_param_sp)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, 0)
    self.safety.init_tests()

  def test_vehicle_specific_interceptor_threshold(self):
    self.safety.set_current_safety_param_sp(HondaSafetyFlagsSP.GAS_INTERCEPTOR |
                                            HondaSafetyFlagsSP.GAS_INTERCEPTOR_THRESHOLD_512)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, 0)
    self.safety.init_tests()

    for gas, pressed in ((492, False), (493, False), (512, False), (513, True)):
      self.safety.set_controls_allowed(True)
      self._rx(self._interceptor_user_gas(gas))
      self.assertEqual(not pressed, self.safety.get_longitudinal_allowed())

  def _driver_gas_on(self):
    self._rx(self._interceptor_user_gas(self.INTERCEPTOR_THRESHOLD + 1))

  def _driver_gas_off(self):
    self._rx(self._interceptor_user_gas(0))


class TestHondaNidecPcmAltSafety(TestHondaNidecPcmSafety):
  """
    Covers the Honda Nidec safety mode with alt SCM messages
  """
  def setUp(self):
    self.packer = CANPackerSafety("acura_ilx_2016_can_generated")
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, HondaSafetyFlags.NIDEC_ALT)
    self.safety.init_tests()

  def _acc_state_msg(self, main_on):
    values = {"MAIN_ON": main_on, "COUNTER": self.cnt_acc_state % 4}
    self.__class__.cnt_acc_state += 1
    return self.packer.make_can_msg_safety("SCM_BUTTONS", self.PT_BUS, values)

  def _button_msg(self, buttons, main_on=False, bus=None):
    bus = self.PT_BUS if bus is None else bus
    values = {"CRUISE_BUTTONS": buttons, "MAIN_ON": main_on, "COUNTER": self.cnt_button % 4}
    self.__class__.cnt_button += 1
    return self.packer.make_can_msg_safety("SCM_BUTTONS", bus, values)


class TestHondaNidecAltGasInterceptorSafety(GasInterceptorSafetyTest, HondaButtonEnableBase, TestHondaNidecSafetyBase):
  """
    Covers the Honda Nidec safety mode with alt SCM messages and gas interceptor, switches to a button-enable car
  """

  TX_MSGS = HONDA_N_COMMON_TX_MSGS + HONDA_N_STOCK_LONGITUDINAL_TX_MSGS + [[0x200, 0]]
  INTERCEPTOR_THRESHOLD = 492

  def setUp(self):
    self.packer = CANPackerSafety("acura_ilx_2016_can_generated")
    self.safety = libsafety_py.libsafety
    self._safety_param_sp = HondaSafetyFlagsSP.GAS_INTERCEPTOR
    self.safety.set_current_safety_param_sp(self._safety_param_sp)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, HondaSafetyFlags.NIDEC_ALT)
    self.safety.init_tests()

  def _driver_gas_on(self):
    self._rx(self._interceptor_user_gas(self.INTERCEPTOR_THRESHOLD + 1))

  def _driver_gas_off(self):
    self._rx(self._interceptor_user_gas(0))

  def _acc_state_msg(self, main_on):
    values = {"MAIN_ON": main_on, "COUNTER": self.cnt_acc_state % 4}
    self.__class__.cnt_acc_state += 1
    return self.packer.make_can_msg_safety("SCM_BUTTONS", self.PT_BUS, values)

  def _button_msg(self, buttons, main_on=False, bus=None):
    bus = self.PT_BUS if bus is None else bus
    values = {"CRUISE_BUTTONS": buttons, "MAIN_ON": main_on, "COUNTER": self.cnt_button % 4}
    self.__class__.cnt_button += 1
    return self.packer.make_can_msg_safety("SCM_BUTTONS", bus, values)


class TestHondaNidecStockLongitudinalSafety(HondaPcmEnableBase, TestHondaNidecSafetyBase):
  TX_MSGS = HONDA_N_COMMON_TX_MSGS + [[0x1A6, 0], ]
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x194, 0x33D]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x194, 0x33D)}

  def setUp(self):
    self.packer = CANPackerSafety("honda_civic_touring_2016_can_generated")
    self.safety = libsafety_py.libsafety
    self._safety_param_sp = HondaSafetyFlagsSP.STOCK_LONGITUDINAL
    self.safety.set_current_safety_param_sp(self._safety_param_sp)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, 0)
    self.safety.init_tests()

  # Nidec doesn't disengage on falling edge of cruise. See comment in safety_honda.h
  def test_disable_control_allowed_from_cruise(self):
    pass

  def _send_brake_msg(self, brake, aeb_req=0, bus=0):
    pass

  def _rx_brake_msg(self, brake, aeb_req=0):
    pass

  def _send_acc_hud_msg(self, pcm_gas, pcm_speed):
    pass

  def test_acc_hud_safety_check(self):
    pass

  def test_acc_hud_gas_pressed_passthrough(self):
    pass

  def test_fwd_hook(self):
    pass

  def test_honda_fwd_brake_latching(self):
    pass

  def test_brake_safety_check(self):
    pass


class TestHondaNidecPcmRlxBridgeSafety(TestHondaNidecPcmAltSafety):
  """
    Covers the Honda Nidec safety mode for the RLX steer-bus bridge: a bridge panda relays the stock
    camera's LKAS_HUD onto the powertrain bus, so 0x33D on bus 0 is a checked RX message rather than
    a relay malfunction
  """
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x194, 0x30C]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x194, 0x30C)}

  BRAKE_SIG = "COMPUTER_BRAKE_HYBRID"
  cnt_lkas_hud = 0

  def setUp(self):
    self.packer = CANPackerSafety("acura_rlx_2017_can_generated")
    self.safety = libsafety_py.libsafety
    self._safety_param_sp = HondaSafetyFlagsSP.NIDEC_HYBRID
    self.safety.set_current_safety_param_sp(self._safety_param_sp)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec,
                                 HondaSafetyFlags.NIDEC_ALT | HondaSafetyFlags.RLX_STEER_BRIDGE)
    self.safety.init_tests()

  def _send_brake_msg(self, brake, aeb_req=0, bus=0):
    values = {"COMPUTER_BRAKE_HYBRID": brake, "AEB_REQ_1": aeb_req}
    return self.packer.make_can_msg_safety("BRAKE_COMMAND", bus, values)

  def _lkas_hud_msg(self, lkas_problem=False, bus=0):
    values = {"LKAS_PROBLEM": lkas_problem, "COUNTER": self.cnt_lkas_hud % 4}
    self.__class__.cnt_lkas_hud += 1
    return self.packer.make_can_msg_safety("LKAS_HUD", bus, values)

  def test_steer_safety_check(self):
    # the RLX's 4 byte STEERING_CONTROL only has a 12 bit torque field
    self.safety.set_controls_allowed(0)
    self.assertTrue(self._tx(self._send_steer_msg(0x0000)))
    self.assertFalse(self._tx(self._send_steer_msg(0x0100)))

  def test_fwd_hook(self):
    # normal operation, not forwarding AEB. LKAS_HUD is no longer statically blocked
    self.FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x194, 0x30C, 0x1FA]}
    self.safety.set_honda_fwd_brake(False)
    HondaBase.test_fwd_hook(self)

    # forwarding AEB brake signal
    self.FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x194, 0x30C]}
    self.safety.set_honda_fwd_brake(True)
    HondaBase.test_fwd_hook(self)

  def test_lkas_hud_rx_check(self):
    # the bridged stock camera LKAS_HUD is expected on the powertrain bus and never a relay malfunction
    self.safety.set_controls_allowed(True)
    for lkas_problem in (False, True):
      self.assertTrue(self._rx(self._lkas_hud_msg(lkas_problem)))
    self.assertFalse(self.safety.get_relay_malfunction())
    self.assertTrue(self.safety.get_controls_allowed())

    # a bad checksum is rejected and disengages
    msg = self._lkas_hud_msg()
    msg[0].data[4] ^= 0x1
    self.assertFalse(self._rx(msg))
    self.assertFalse(self.safety.get_controls_allowed())

    # so are repeated counter skips
    for i in range(MAX_WRONG_COUNTERS + 1):
      self.__class__.cnt_lkas_hud += 1
      if i < MAX_WRONG_COUNTERS:
        self.safety.set_controls_allowed(True)
        self._rx(self._lkas_hud_msg())
      else:
        self.assertFalse(self._rx(self._lkas_hud_msg()))
        self.assertFalse(self.safety.get_controls_allowed())

    # recover with good messages
    for _ in range(2):
      self._rx(self._lkas_hud_msg())
    self.assertTrue(self._rx(self._lkas_hud_msg()))


# ********************* Honda Bosch **********************


class TestHondaBoschSafetyBase(HondaBase):
  PT_BUS = 1
  STEER_BUS = 0
  BUTTONS_BUS = 1

  TX_MSGS = [[0xE4, 0], [0xE5, 0], [0x296, 1], [0x33D, 0], [0x33DA, 0], [0x33DB, 0]]
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0xE5, 0x33D, 0x33DA, 0x33DB]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0xE5, 0x33D, 0x33DA, 0x33DB)}  # STEERING_CONTROL, BOSCH_SUPPLEMENTAL_1

  def setUp(self):
    self.packer = CANPackerSafety("honda_civic_hatchback_ex_2017_can_generated")
    self.safety = libsafety_py.libsafety

  def _alt_brake_msg(self, brake):
    values = {"BRAKE_PRESSED": brake, "COUNTER": self.cnt_brake % 4}
    self.__class__.cnt_brake += 1
    return self.packer.make_can_msg_safety("BRAKE_MODULE", self.PT_BUS, values)

  def _send_brake_msg(self, brake):
    pass

  def test_spam_cancel_safety_check(self):
    self.safety.set_controls_allowed(0)
    self.assertTrue(self._tx(self._button_msg(Btn.CANCEL, bus=self.BUTTONS_BUS)))
    self.assertFalse(self._tx(self._button_msg(Btn.RESUME, bus=self.BUTTONS_BUS)))
    self.assertFalse(self._tx(self._button_msg(Btn.SET, bus=self.BUTTONS_BUS)))
    # do not block resume if we are engaged already
    self.safety.set_controls_allowed(1)
    self.assertTrue(self._tx(self._button_msg(Btn.RESUME, bus=self.BUTTONS_BUS)))


class TestHondaBoschAltBrakeSafetyBase(TestHondaBoschSafetyBase):
  """
    Base Bosch safety test class with an alternate brake message
  """
  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.ALT_BRAKE)
    self.safety.init_tests()

  def _user_brake_msg(self, brake):
    return self._alt_brake_msg(brake)

  def test_alt_brake_rx_hook(self):
    self.safety.set_honda_alt_brake_msg(1)
    self.safety.set_controls_allowed(1)
    msg = self._alt_brake_msg(0)
    self.assertTrue(self._rx(msg))
    msg[0].data[2] = msg[0].data[2] & 0xF0  # invalidate checksum
    self.assertFalse(self._rx(msg))
    self.assertFalse(self.safety.get_controls_allowed())

  def test_alt_disengage_on_brake(self):
    self.safety.set_honda_alt_brake_msg(1)
    self.safety.set_controls_allowed(1)
    self._rx(self._alt_brake_msg(1))
    self.assertFalse(self.safety.get_controls_allowed())

    self.safety.set_honda_alt_brake_msg(0)
    self.safety.set_controls_allowed(1)
    self._rx(self._alt_brake_msg(1))
    self.assertTrue(self.safety.get_controls_allowed())


class TestHondaBoschSafety(HondaPcmEnableBase, TestHondaBoschSafetyBase):
  """
    Covers the Honda Bosch safety mode with stock longitudinal
  """
  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, 0)
    self.safety.init_tests()

  def test_supplemental_control(self):
    self.assertTrue(self._tx(common.make_msg(0, 0xE5, dat=(0x10800004).to_bytes(8, "little"))))


class TestHondaBoschAltBrakeSafety(HondaPcmEnableBase, TestHondaBoschAltBrakeSafetyBase):
  """
    Covers the Honda Bosch safety mode with stock longitudinal and an alternate brake message
  """


class TestHondaBoschLongSafety(HondaButtonEnableBase, TestHondaBoschSafetyBase):
  """
    Covers the Honda Bosch safety mode with longitudinal control
  """
  NO_GAS = -30000
  MAX_GAS = 2000
  MAX_ACCEL = 2.0  # accel is used for brakes, but openpilot can set positive values
  MIN_ACCEL = -3.5

  STEER_BUS = 1
  TX_MSGS = [[0xE4, 1], [0x1DF, 1], [0x1EF, 1], [0x1FA, 1], [0x30C, 1], [0x33D, 1], [0x33DA, 1], [0x33DB, 1], [0x39F, 1], [0x18DAB0F1, 1]]
  FWD_BLACKLISTED_ADDRS = {}
  # 0x1DF is to test that radar is disabled
  RELAY_MALFUNCTION_ADDRS = {1: (0xE4, 0x1DF, 0x33D, 0x33DA, 0x33DB)}  # STEERING_CONTROL, ACC_CONTROL

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.BOSCH_LONG)
    self.safety.init_tests()

  def _send_gas_brake_msg(self, gas, accel):
    values = {
      "GAS_COMMAND": gas,
      "ACCEL_COMMAND": accel,
      "BRAKE_REQUEST": accel < 0,
    }
    return self.packer.make_can_msg_safety("ACC_CONTROL", self.PT_BUS, values)

  # Longitudinal doesn't need to send buttons
  def test_spam_cancel_safety_check(self):
    pass

  def test_diagnostics(self):
    tester_present = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x02\x3E\x80\x00\x00\x00\x00\x00")
    self.assertTrue(self._tx(tester_present))

    not_tester_present = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x03\xAA\xAA\x00\x00\x00\x00\x00")
    self.assertFalse(self._tx(not_tester_present))

    # the radar disable requests are only allowed on CAN FD
    ext_diag = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x02\x10\x03\x00\x00\x00\x00\x00")
    self.assertFalse(self._tx(ext_diag))
    comm_control_disable = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x03\x28\x83\x03\x00\x00\x00\x00")
    self.assertFalse(self._tx(comm_control_disable))

  def test_gas_safety_check(self):
    for controls_allowed in [True, False]:
      for gas in np.arange(self.NO_GAS, self.MAX_GAS + 2000, 100):
        accel = 0 if gas < 0 else gas / 1000
        self.safety.set_controls_allowed(controls_allowed)
        send = (controls_allowed and 0 <= gas <= self.MAX_GAS) or gas == self.NO_GAS
        self.assertEqual(send, self._tx(self._send_gas_brake_msg(gas, accel)), (controls_allowed, gas, accel))

  def test_brake_safety_check(self):
    for controls_allowed in [True, False]:
      for accel in np.arange(self.MIN_ACCEL - 1, self.MAX_ACCEL + 1, 0.01):
        accel = round(accel, 2)  # floats might not hit exact boundary conditions without rounding
        self.safety.set_controls_allowed(controls_allowed)
        send = self.MIN_ACCEL <= accel <= self.MAX_ACCEL if controls_allowed else accel == 0
        self.assertEqual(send, self._tx(self._send_gas_brake_msg(self.NO_GAS, accel)), (controls_allowed, accel))

  def test_block_aeb(self):
    for controls_allowed in [True, False]:
      self.safety.set_controls_allowed(controls_allowed)
      for aeb_signals in ({"AEB_STATUS": 1}, {"AEB_PREPARE": 1}, {"AEB_BRAKING": 1}):
        values = {"GAS_COMMAND": self.NO_GAS, "ACCEL_COMMAND": 0, **aeb_signals}
        msg = self.packer.make_can_msg_safety("ACC_CONTROL", self.PT_BUS, values)
        self.assertFalse(self._tx(msg), msg=aeb_signals)
      self.assertTrue(self._tx(self._send_gas_brake_msg(self.NO_GAS, 0)))


class TestHondaBoschRadarlessSafetyBase(TestHondaBoschSafetyBase):
  """Base class for radarless Honda Bosch"""
  PT_BUS = 0
  STEER_BUS = 0
  BUTTONS_BUS = 2  # camera controls ACC, need to send buttons on bus 2

  TX_MSGS = [[0xE4, 0], [0x296, 2], [0x33D, 0], [0x6CD5554, 0], [0xF31AA54, 0], [0x6CD5557, 0]]
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x33D, 0x6CD5554, 0xF31AA54, 0x6CD5557]}
  # STEERING_CONTROL, LANE_PATH, LKAS_HUD_2, HUD_OBJECTS
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x33D, 0x6CD5554, 0xF31AA54, 0x6CD5557)}

  def setUp(self):
    self.packer = CANPackerSafety("honda_bosch_radarless_generated")
    self.safety = libsafety_py.libsafety

  def test_buttons_fwd(self):
    # SCM_BUTTONS (0x296) forwards to the camera unless OP's replacement button stream is flowing
    # (engaged + a recent OP SCM_BUTTONS tx on the camera bus). The camera needs the message content
    # beyond the buttons, so the block fails safe back to forwarding when OP stops sending (e.g. it
    # refuses to engage even though the panda's button state machine allowed controls).
    self.safety.set_controls_allowed(False)
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))

    # engaged but OP not sending buttons: keep forwarding
    self.safety.set_controls_allowed(True)
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))

    # OP button stream flowing: block the stock buttons
    self.assertTrue(self._tx(self._button_msg(Btn.NONE, bus=2)))
    self.assertEqual(-1, self.safety.safety_fwd_hook(0, 0x296))

    # never blocked while disengaged
    self.safety.set_controls_allowed(False)
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))
    self.safety.set_controls_allowed(True)
    self.assertEqual(-1, self.safety.safety_fwd_hook(0, 0x296))

    # freshness decays after 10 stock button frames without an OP tx
    for _ in range(10):
      self._rx(self._button_msg(Btn.NONE, main_on=True))
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))


class TestHondaBoschRadarlessSafety(HondaPcmEnableBase, TestHondaBoschRadarlessSafetyBase):
  """
    Covers the Honda Bosch Radarless safety mode with stock longitudinal
  """

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.RADARLESS)
    self.safety.init_tests()


class TestHondaBoschRadarlessAltBrakeSafety(HondaPcmEnableBase, TestHondaBoschRadarlessSafetyBase, TestHondaBoschAltBrakeSafetyBase):
  """
    Covers the Honda Bosch Radarless safety mode with stock longitudinal and an alternate brake message
  """

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.RADARLESS | HondaSafetyFlags.ALT_BRAKE)
    self.safety.init_tests()


class TestHondaBoschRadarlessLongSafety(common.LongitudinalAccelSafetyTest, HondaButtonEnableBase,
                                        TestHondaBoschRadarlessSafetyBase):
  """
    Covers the Honda Bosch Radarless safety mode with longitudinal control
  """
  TX_MSGS = [[0xE4, 0], [0x33D, 0], [0x1C8, 0], [0x30C, 0], [0x296, 2], [0x6CD5554, 0], [0xF31AA54, 0], [0x6CD5557, 0]]
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x33D, 0x1C8, 0x30C, 0x6CD5554, 0xF31AA54, 0x6CD5557]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x1C8, 0x30C, 0x33D, 0x6CD5554, 0xF31AA54, 0x6CD5557)}

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.RADARLESS | HondaSafetyFlags.BOSCH_LONG)
    self.safety.init_tests()

  def _accel_msg(self, accel):
    values = {
      "ACCEL_COMMAND": accel,
    }
    return self.packer.make_can_msg_safety("ACC_CONTROL", self.PT_BUS, values)

  # Longitudinal doesn't need to send buttons
  def test_spam_cancel_safety_check(self):
    pass

  def test_block_aeb(self):
    for controls_allowed in [True, False]:
      self.safety.set_controls_allowed(controls_allowed)
      for aeb_signals in ({"AEB_STATUS": 1}, {"AEB_PREPARE": 1}, {"AEB_BRAKING": 1}):
        values = {"ACCEL_COMMAND": 0, **aeb_signals}
        msg = self.packer.make_can_msg_safety("ACC_CONTROL", self.PT_BUS, values)
        self.assertFalse(self._tx(msg), msg=aeb_signals)
      self.assertTrue(self._tx(self._accel_msg(0)))


class TestHondaBoschRadarlessLongNoEngineDataMsgSafety(TestHondaBoschRadarlessLongSafety):
  """
    Covers the Honda Bosch Radarless safety mode with longitudinal control and no engine_data message
  """

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch,
                                 HondaSafetyFlags.RADARLESS | HondaSafetyFlags.BOSCH_LONG | HondaSafetyFlags.NO_ENGINE_DATA_MSG)
    self.safety.init_tests()

  def _rx_signal_state(self, msg):
    state = super()._rx_signal_state(msg)
    if msg.addr != 0x20E:
      return state
    # Padding changes the recomputed checksum. Verify the exact dedup key,
    # then compare every other bit, including the counter and motion state.
    ffi = libsafety_py.ffi
    pos = ffi.offsetof("SafetyCopy", "state") + ffi.offsetof("SafetyState", "honda_abs_prev_counter_checksum")
    self.assertEqual(state[pos], msg.data[7] & 0x3F)
    return state[:pos] + bytes([state[pos] & 0xF0]) + state[pos+1:]

  def test_abs_repeat_and_new_sample(self):
    first = self._speed_msg(4)
    self.assertTrue(self._rx(first))
    self.assertTrue(self.safety.get_vehicle_moving())
    self.assertTrue(self._rx(first))
    self.assertTrue(self.safety.get_vehicle_moving())
    self.assertTrue(self._rx(self._speed_msg(0)))
    self.assertFalse(self.safety.get_vehicle_moving())

  # ABS_SENSOR values increase with movement. Change in sum of units per message approximates units of XMISSION_SPEED.
  def _speed_msg(self, speed):
    self._abs_tick = getattr(self, '_abs_tick', 0) + speed
    values = {
      "ABS_SENSOR_FL": (self._abs_tick // 4) % 256,
      "ABS_SENSOR_FR": (self._abs_tick // 4) % 256,
      "ABS_SENSOR_RL": (self._abs_tick // 4) % 256,
      "ABS_SENSOR_RR": ((self._abs_tick // 4) + (self._abs_tick % 4)) % 256,
    }
    return self.packer.make_can_msg_safety("ABS_SENSOR", self.PT_BUS, values)


class TestHondaBoschCANFDSafetyBase(TestHondaBoschSafetyBase):
  """Base class for CANFD Honda Bosch"""
  PT_BUS = 0
  STEER_BUS = 0
  BUTTONS_BUS = 0

  TX_MSGS = [[0xE4, 0], [0x296, 0], [0x296, 2], [0x33D, 0]]
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x33D]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x33D)}

  def setUp(self):
    self.packer = CANPackerSafety("honda_common_canfd_generated")
    self.safety = libsafety_py.libsafety

  def test_buttons_fwd(self):
    # SCM_BUTTONS (0x296) forwards to the camera unless OP's replacement button stream is flowing
    # (engaged + a recent OP SCM_BUTTONS tx on the camera bus); see the radarless variant of this test
    self.safety.set_controls_allowed(True)
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))

    self.assertTrue(self._tx(self._button_msg(Btn.NONE, bus=2)))
    self.assertEqual(-1, self.safety.safety_fwd_hook(0, 0x296))

    self.safety.set_controls_allowed(False)
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))

    self.safety.set_controls_allowed(True)
    for _ in range(10):
      self._rx(self._button_msg(Btn.NONE, main_on=True))
    self.assertEqual(2, self.safety.safety_fwd_hook(0, 0x296))

  def test_radar_diag_response_fwd(self):
    # the radar's UDS responses (0x18DAF1B0) never forward to the camera: the radar disable handshake
    # happens after the relay is open on CAN FD
    self.safety.set_controls_allowed(False)
    self.assertEqual(-1, self.safety.safety_fwd_hook(0, 0x18DAF1B0))
    self.safety.set_controls_allowed(True)
    self.assertEqual(-1, self.safety.safety_fwd_hook(0, 0x18DAF1B0))

  def test_buttons_tx_camera_bus(self):
    # Buttons to the camera (bus 2): cancel-only while disengaged, any button while engaged
    # (OP takes over SCM_BUTTONS towards the camera when engaged)
    self.safety.set_controls_allowed(0)
    self.assertTrue(self._tx(self._button_msg(Btn.CANCEL, bus=2)))
    self.assertFalse(self._tx(self._button_msg(Btn.RESUME, bus=2)))
    self.assertFalse(self._tx(self._button_msg(Btn.SET, bus=2)))
    self.safety.set_controls_allowed(1)
    self.assertTrue(self._tx(self._button_msg(Btn.NONE, bus=2)))
    self.assertTrue(self._tx(self._button_msg(Btn.RESUME, bus=2)))


class TestHondaBoschCANFDSafety(HondaPcmEnableBase, TestHondaBoschCANFDSafetyBase):
  """
    Covers the Honda Bosch CANFD safety mode with stock longitudinal
  """

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.BOSCH_CANFD)
    self.safety.init_tests()


class TestHondaBoschCANFDAltBrakeSafety(HondaPcmEnableBase, TestHondaBoschCANFDSafetyBase, TestHondaBoschAltBrakeSafetyBase):
  """
    Covers the Honda Bosch CANFD safety mode with stock longitudinal and an alternate brake message
  """

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.BOSCH_CANFD | HondaSafetyFlags.ALT_BRAKE)
    self.safety.init_tests()


class TestHondaBoschCANFDLongSafety(TestHondaBoschLongSafety, TestHondaBoschCANFDSafetyBase):
  """
    Covers the Honda Bosch CANFD safety mode with longitudinal control
  """

  PT_BUS = 0
  STEER_BUS = 0
  BUTTONS_BUS = 0

  TX_MSGS = [[0xE4, 0], [0x1DF, 0],  [0x1EF, 0], [0x30C, 0], [0x33D, 0], [0x39F, 0], [0x296, 2], [0x18DAB0F1, 0], [0x310, 0], [0x310, 2]]
  FWD_BLACKLISTED_ADDRS = {2: [0xE4, 0x1DF, 0x33D]}
  RELAY_MALFUNCTION_ADDRS = {0: (0xE4, 0x1DF, 0x33D)}  # STEERING_CONTROL / ACC_CONTROL / LKAS_HUD

  def setUp(self):
    super().setUp()
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, HondaSafetyFlags.BOSCH_CANFD | HondaSafetyFlags.BOSCH_LONG)
    self.safety.init_tests()

  def test_diagnostics(self):
    # CAN FD silences the radar from CarController after the relay opens, so exactly the extended
    # diagnostic session and the suppressed-response CommunicationControl disable are allowed too
    tester_present = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x02\x3E\x80\x00\x00\x00\x00\x00")
    self.assertTrue(self._tx(tester_present))
    ext_diag = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x02\x10\x03\x00\x00\x00\x00\x00")
    self.assertTrue(self._tx(ext_diag))
    comm_control_disable = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x03\x28\x83\x03\x00\x00\x00\x00")
    self.assertTrue(self._tx(comm_control_disable))

    # anything else stays blocked, including re-enabling the radar and non-zero trailing bytes
    comm_control_enable = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x03\x28\x80\x03\x00\x00\x00\x00")
    self.assertFalse(self._tx(comm_control_enable))
    not_tester_present = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x03\xAA\xAA\x00\x00\x00\x00\x00")
    self.assertFalse(self._tx(not_tester_present))
    trailing_bytes = libsafety_py.make_CANPacket(0x18DAB0F1, self.PT_BUS, b"\x02\x10\x03\x00\x00\x00\x00\x01")
    self.assertFalse(self._tx(trailing_bytes))


class TestHondaNidecHybridSafety(TestHondaNidecPcmSafety):
  """
    Covers the Honda Nidec safety mode with hybrid brake
  """

  BRAKE_SIG = "COMPUTER_BRAKE_HYBRID"

  def setUp(self):
    self.packer = CANPackerSafety("honda_clarity_hybrid_2018_can_generated")
    self.safety = libsafety_py.libsafety
    self._safety_param_sp = HondaSafetyFlagsSP.NIDEC_HYBRID
    self.safety.set_current_safety_param_sp(self._safety_param_sp)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, 0)
    self.safety.init_tests()


class _HondaAngleSetup:
  """
    Angle-mode safety class setup: the sunnypilot safety param SP_PARAM (MEPS_ANGLE + the profile row in bits 15:13), the
    regular param SAFETY_PARAM and the DBC the harness packs with. Put first in the bases: it runs the harness setUp, then
    reconfigures. The shared libsafety keeps the sunnypilot param, so tearDown clears it.
  """
  SAFETY_MODEL = CarParams.SafetyModel.hondaNidec
  SAFETY_PARAM = 0
  SP_PARAM = 0
  DBC = None

  def setUp(self):
    super().setUp()
    if self.DBC is not None:
      self.packer = CANPackerSafety(self.DBC)
    self._safety_param_sp = self.SP_PARAM
    self.safety.set_current_safety_param_sp(self._safety_param_sp)
    self.safety.set_safety_hooks(self.SAFETY_MODEL, self.SAFETY_PARAM)
    self.safety.init_tests()

  def tearDown(self):
    super().tearDown()
    self.safety.set_current_safety_param_sp(0)


class _HondaAngleStandardTests:
  """
    The standard angle harness (common.AngleSteeringSafetyTest: test_rt_limits, test_angle_cmd_when_enabled's boundary
    sweep, test_angle_violation) for the Honda rule's own frame format: steering = v3 DRIVE 0x4C (build 0x15 never yields;
    YIELD 0x0C and 0x4D are blocked) with byte 3 = 0,
    STANDBY = 0x0D with target 0. Mixed into every Honda angle class; needs _start, _lim, _step, _v3_msg, _meas_msg.
  """
  SWEEP_SPEEDS = (1.5, 3., 5., 8., 10., 12., 15., 20., 25., 30., 40.)   # the EPS jump table knots and the limit table's ends
  RT_MAX_MSGS = int(100 * common.RT_INTERVAL / 1e6 * 1.2 + 1)           # the standard's 1.2x buffer at 100 Hz: 31

  def _refresh(self, meas):
    self._rx(self._meas_msg(meas))

  def test_rt_limits(self):
    # the standard test_rt_limits at 100 Hz: steering frames per 250 ms window, all else valid (target = the wheel)
    for b2 in (0x4C,):
      self._start(0, 10.)
      for i in range(self.RT_MAX_MSGS * 2):
        self.assertEqual(i <= self.RT_MAX_MSGS, self._tx(self._v3_msg(0, b2)), (b2, i))
      # one under the interval does nothing (the wheel stays fresh: only the real-time window can block)
      self.safety.set_timer(1_000_000 + common.RT_INTERVAL - 1)
      self._refresh(0)
      for _ in range(5):
        self.assertFalse(self._tx(self._v3_msg(0, b2)))
      # at the interval one frame is still over the count, then the window starts over
      self.safety.set_timer(1_000_000 + common.RT_INTERVAL)
      self._refresh(0)
      self.assertFalse(self._tx(self._v3_msg(0, b2)))
      for _ in range(5):
        self.assertTrue(self._tx(self._v3_msg(0, b2)))

  def test_rt_sustained_stream_faster_than_100hz_blocked(self):
    # a 200 Hz stream moving by one step per frame (every frame inside the per-frame limits) is blocked in its window,
    # a 100 Hz stream of the same frames is never blocked
    for v in (3., 10., 20.):
      step = self._step(v) - 1
      for period_us, blocked in ((10_000, False), (5_000, True)):
        self._start(0, v)
        now, passed = 1_000_000, []
        for i in range(120):
          now += period_us
          self.safety.set_timer(now)
          self._refresh(0)
          passed.append(self._tx(self._v3_msg(step * (i % 2), 0x4C)))
        self.assertEqual(not all(passed), blocked, (v, period_us))
        if blocked:
          self.assertTrue(all(passed[:self.RT_MAX_MSGS]), v)         # up to the count it is a legal stream
          self.assertFalse(passed[self.RT_MAX_MSGS + 1], v)          # then the window blocks it

  def test_rt_window_counts_only_steering_and_resets_when_not_steering(self):
    self._start(0, 10.)
    for _ in range(100):                                              # STANDBY frames are not counted
      self.assertTrue(self._tx(self._v3_msg(0, 0x0D)))
    for _ in range(20):
      self.assertTrue(self._tx(self._v3_msg(0, 0x4C)))
    self.assertTrue(self._tx(self._v3_msg(0, 0x0D)))                  # not steering: the window starts over
    for _ in range(20):
      self.assertTrue(self._tx(self._v3_msg(0, 0x4C)))              # 40 frames in one timestamp, passes only with the reset
    for _ in range(self.RT_MAX_MSGS):
      self._tx(self._v3_msg(0, 0x4C))
    self.assertFalse(self._tx(self._v3_msg(0, 0x4C)))                 # every DRIVE frame counts
    self.safety.set_controls_allowed(False)                           # no lateral: blocked and the window is reset too
    self.assertFalse(self._tx(self._v3_msg(0, 0x4C)))
    self._start(0, 10.)
    for i in range(self.RT_MAX_MSGS + 1):
      self.assertTrue(self._tx(self._v3_msg(0, 0x4C)), i)

  def test_angle_cmd_boundary_sweep(self):
    # test_angle_cmd_when_enabled: at each speed, both signs: the step from the wheel and the 3.6 m/s^2 limit pass exactly
    # at their value and fail one count over (the limit's frame measured one step inside it)
    for v in self.SWEEP_SPEEDS:
      lim, step = self._lim(v), self._step(v)
      for sign in (1, -1):
        for meas in (0, sign * (lim // 3), sign * (lim - step)):
          # the step boundary (inside the limit)
          for delta, ok in ((step, True), (step + 1, False), (-step, True), (-step - 1, False)):
            target = meas + delta
            if abs(target) > lim:
              continue
            self._start(meas, v)
            self.assertEqual(ok, self._tx(self._v3_msg(target, 0x4C)), (v, meas, target))
        # the limit boundary: the wheel one step inside it
        self._start(sign * (lim - step), v)
        self.assertTrue(self._tx(self._v3_msg(sign * lim, 0x4C)), (v, sign))
        self._start(sign * (lim - step), v)
        self.assertFalse(self._tx(self._v3_msg(sign * (lim + 1), 0x4C)), (v, sign))

  def test_angle_cmd_boundary_from_last_target(self):
    # the same step boundary from the last target (a second DRIVE frame), both frame types
    for v in self.SWEEP_SPEEDS:
      step = self._step(v)
      for b2 in (0x4C,):
        for last in (0, step, -step):
          self._start(0, v)
          self.assertTrue(self._tx(self._v3_msg(last, b2)), (v, last))
          self.assertTrue(self._tx(self._v3_msg(last + step, b2)), (v, last))
          self._start(0, v)
          self.assertTrue(self._tx(self._v3_msg(last, b2)), (v, last))
          self.assertFalse(self._tx(self._v3_msg(last + step + 1, b2)), (v, last))

  def test_angle_violation_blocked_until_reset(self):
    # test_angle_violation: after a violation the target is measured from the wheel again; the same target stays blocked
    # (it would have passed from the last target) until a non-steering frame resets, then it passes only near the wheel
    for v in (3., 10., 20.):
      step = self._step(v)
      for b2 in (0x4C,):
        self._start(0, v)
        self.assertTrue(self._tx(self._v3_msg(step, b2)))
        bad = 3 * step
        self.assertFalse(self._tx(self._v3_msg(bad, b2)), v)
        for _ in range(3):
          self.assertFalse(self._tx(self._v3_msg(bad, b2)), v)       # repeated: still blocked
        self.assertFalse(self._tx(self._v3_msg(2 * step + 1, b2)), v)
        self.assertTrue(self._tx(self._v3_msg(0x00, 0x0D)))           # reset
        self.assertFalse(self._tx(self._v3_msg(bad, b2)), v)
        self.assertTrue(self._tx(self._v3_msg(0, 0x0D)))
        self.assertTrue(self._tx(self._v3_msg(step, b2)), v)          # back within a step of the wheel
        self.assertTrue(self._tx(self._v3_msg(2 * step, b2)), v)


def _advance(test, dt_us=10_000):
  # one 100 Hz control frame later (the angle rule's real-time window counts steering frames per 250 ms); _start resets
  # the clock to 1 s
  test._now = getattr(test, "_now", 1_000_000) + dt_us
  test.safety.set_timer(test._now)


class TestHondaNidecClarityAngleSafety(_HondaAngleSetup, _HondaAngleStandardTests, TestHondaNidecHybridSafety):
  """
    Clarity on the angle-mode EPS build (safety bit MEPS_ANGLE), protocol v3: 0xE4 bytes 0-1 are an angle target
    (0x14A raw, 0.1 deg) in an angle frame (byte 2 bits 3:2 = 3 with the request bit 0; 0x4C DRIVE, YIELD 0x0C is blocked); STANDBY
    (0x0D, target 0) while not steering; byte 3 always 0. Every Nidec hybrid test still runs; the angle rule only
    tightens 0xE4.
  """
  DBC = "honda_clarity_hybrid_2018_can_generated"
  SP_PARAM = HondaSafetyFlagsSP.NIDEC_HYBRID | HondaSafetyFlagsSP.MEPS_ANGLE
  ANGLE_MAX_CAN = 5785    # the 500 deg published cap in linear units + 1 (0.1 deg)

  # EPS jump threshold (honda.h), speed m/s -> 0.1 deg per frame
  JUMP = ([0., 5., 8., 10., 12., 15., 20., 25., 30.], [40, 40, 31, 25, 19, 10, 10, 10, 10])

  @staticmethod
  def _b2(request, payload):
    # request and payload: a v3 DRIVE frame; neither: STANDBY; one alone: the retired v2 bits (bit 7 / bit 5), no marker
    if request and payload:
      return 0x4C
    if not request and not payload:
      return 0x0D
    return (0x80 if request else 0) | (0x20 if payload else 0)

  def _angle_msg(self, target, request=True, payload=True, byte3=0):
    b2 = self._b2(request, payload)
    values = {"STEER_TORQUE": target, "STEER_TORQUE_REQUEST": (b2 >> 7) & 1, "SET_ME_X00": b2 & 0x7F, "SET_ME_X00_2": byte3}
    return self.packer.make_can_msg_safety("STEERING_CONTROL", self.STEER_BUS, values)

  def _sender_msg(self, raw, sent):
    # what CarController sends from the sender's output (meps_protocol.py): DRIVE while steering, else STANDBY (never YIELD)
    return self._v3_msg(raw if sent else 0, 0x4C if sent else 0x0D)

  def _lin_msg(self, raw, counter=None, corrupt=False):
    values = {"LINEAR_ANGLE": -raw / 10., "PUBLISHED_ANGLE": -raw / 10.}
    if counter is not None:
      values["COUNTER"] = counter
    msg = self.packer.make_can_msg_safety("EPS_LINEAR_ANGLE", self.PT_BUS, values)
    if corrupt:
      msg.data[7] ^= 0x01
    return msg

  def _set_meas(self, raw, checksum_ok=True):
    for _ in range(6):
      self._rx(self._lin_msg(raw, corrupt=not checksum_ok))

  def _meas_msg(self, raw):
    return self._lin_msg(raw)

  def _set_speed(self, v_ms):
    for _ in range(6):
      self._rx(self._speed_msg(v_ms * 3.6))

  def _std(self, v_ms):
    from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
    return cam.std_angle_limit(v_ms)

  def _v3_msg(self, target, b2):
    # protocol v3: byte 2 = DRIVE 0x4C or STANDBY 0x0D (any other value is for the blocked cases), request 0, byte 3 0
    values = {"STEER_TORQUE": target, "STEER_TORQUE_REQUEST": (b2 >> 7) & 1, "SET_ME_X00": b2 & 0x7F, "SET_ME_X00_2": 0}
    return self.packer.make_can_msg_safety("STEERING_CONTROL", self.STEER_BUS, values)

  def test_v3_standby_always_allowed_and_angle_frames_need_lateral(self):
    for allowed in (False, True):
      self.safety.set_controls_allowed(allowed)
      self.assertTrue(self._tx(self._v3_msg(0, 0x0D)))
      self.assertFalse(self._tx(self._v3_msg(0, 0x4D)))          # only 0x0D is STANDBY
      self.assertFalse(self._tx(self._v3_msg(10, 0x0D)))         # STANDBY carries no target
    self.safety.set_controls_allowed(False)
    for b2 in (0x4C,):
      self.assertFalse(self._tx(self._v3_msg(0, b2)), b2)          # no angle frame without lateral, even target 0

  def test_v3_malformed_marker_blocked(self):
    self._start(0, 20.)
    for b2 in (0x0E, 0x0F, 0x1C, 0x2C, 0x3C, 0x5C, 0x8C, 0xCC, 0x8D):
      self.assertFalse(self._tx(self._v3_msg(0, b2)), hex(b2))

  def test_v3_byte3_must_be_zero(self):
    self._start(0, 20.)
    values = {"STEER_TORQUE": 0, "STEER_TORQUE_REQUEST": 0, "SET_ME_X00": 0x4C, "SET_ME_X00_2": 0xF1}
    self.assertFalse(self._tx(self.packer.make_can_msg_safety("STEERING_CONTROL", self.STEER_BUS, values)))

  def test_v3_angle_frames_get_the_angle_rule(self):
    for b2 in (0x4C,):
      self._start(0, 20.)
      step = self._step(20.)
      self.assertTrue(self._tx(self._v3_msg(0, 0x0D)))             # not steering: the next target starts from the wheel
      self.assertTrue(self._tx(self._v3_msg(0, b2)))
      self.assertTrue(self._tx(self._v3_msg(step, b2)))
      self.assertFalse(self._tx(self._v3_msg(step + 2 * step + 1, b2)), b2)   # over one jerk step
      self.assertFalse(self._tx(self._v3_msg(self._lim(20.) + 10, b2)))       # over the 3.6 m/s^2 angle

  def _alim(self, v_ms):
    from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
    return cam.angle_limit(v_ms)

  def _sender(self):
    from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
    return cam.AngleModeSender()

  def _lim(self, v_ms):
    # panda's 3.6 m/s^2 angle at speed - 1 m/s (0.1 deg), the same function the sender uses at its own speed
    return int(self._std(max(v_ms - 1., 1.)) * 10 + 1)

  def _step(self, v_ms):
    s = max(v_ms - 1., 1.)
    return int(min(self._std(s) * 10 / 100., float(np.interp(s, *self.JUMP))) + 1)

  def _start(self, meas=0, v_ms=10., allowed=True):
    self._now = 1_000_000
    self.safety.set_timer(1_000_000)
    self.safety.set_controls_allowed(allowed)
    self._set_speed(v_ms)
    self._set_meas(meas)
    self.assertTrue(self._tx(self._angle_msg(0, False, False)))   # not steering: the next target starts from the wheel
    self.safety.set_controls_allowed(allowed)

  def test_angle_frames_need_lateral(self):
    # the audit's case: a target of 0 with request + payload is "steer to center", not "no torque"
    self._start(allowed=False)
    for target, request, payload in ((0, True, True), (0, True, False), (0, False, True), (100, False, False), (100, True, True)):
      self.assertFalse(self._tx(self._angle_msg(target, request, payload)), (target, request, payload))
    self.assertTrue(self._tx(self._angle_msg(0, False, False)))      # STANDBY
    self.assertFalse(self._tx(self._angle_msg(0, False, False, byte3=0xF1)))   # byte 3 is always 0

  def test_inactive_frame_is_standby_or_zero(self):
    self._start()
    self.assertFalse(self._tx(self._angle_msg(0, True, False)))      # the request bit
    self.assertFalse(self._tx(self._angle_msg(0, False, True)))      # the retired payload bit
    self.assertFalse(self._tx(self._angle_msg(100, False, False)))   # STANDBY carries no target
    self.assertTrue(self._tx(self._angle_msg(0, False, False)))
    self.assertTrue(self._tx(self._v3_msg(0, 0x00)))                 # an all-zero frame (no marker) passes too
    self.assertFalse(self._tx(self._v3_msg(100, 0x00)))              # a torque word on an angle car

  def test_first_target_within_one_step_of_the_wheel(self):
    for v in (3., 10., 21.):
      step = self._step(v)
      for meas in (-100, 0, 150):
        for offset, ok in ((0, True), (step, True), (-step, True), (step + 1, False), (-step - 1, False), (900, False)):
          self._start(meas, v)
          self.assertEqual(ok, self._tx(self._angle_msg(meas + offset)), (v, meas, offset))

  def test_step_limit_by_speed(self):
    for v in (0., 3., 6., 9., 11., 13., 16., 21., 31., 40.):
      step = self._step(v)
      for sign in (1, -1):
        self._start(0, v)
        self.assertTrue(self._tx(self._angle_msg(0)))
        self.assertTrue(self._tx(self._angle_msg(sign * step)), (v, step))
        self.assertFalse(self._tx(self._angle_msg(sign * (2 * step + 1))), (v, step))
        # after a violation the last target is the measured angle: the next one starts from the wheel
        self.assertFalse(self._tx(self._angle_msg(sign * (step + 1))))
        self.assertTrue(self._tx(self._angle_msg(sign * step)))

  def test_jerk_step_is_the_standard_rate(self):
    # 3.6 m/s^3 = the 3.6 m/s^2 angle per second; at 21 m/s (panda speed 20) that is 31.8 deg/s, 0.318 deg per frame
    self.assertEqual(self._step(21.), 4)
    self.assertEqual(self._step(3.), 41)    # low speed: the EPS jump threshold (4 deg/frame) is tighter

  def test_lateral_accel_limit(self):
    # absolute: no exemption for moving back in or for an engage at the wheel
    for v in (1., 2., 6., 11., 17., 21., 31., 40.):
      lim = self._lim(v)
      self.assertLessEqual(lim, self.ANGLE_MAX_CAN)
      for b2 in (0x4C,):
        self._start(lim, v)
        self.assertTrue(self._tx(self._v3_msg(lim, b2)), (v, lim))
        self.assertFalse(self._tx(self._v3_msg(lim + 1, b2)), (v, lim))
        self._start(-lim - 5, v)
        self.assertFalse(self._tx(self._v3_msg(-lim - 5, b2)), (v, lim))   # engage beyond the limit
        self.assertFalse(self._tx(self._v3_msg(-lim - 2, b2)), (v, lim))   # moving back in, still beyond

  def test_held_target_as_the_limit_shrinks(self):
    lim10 = self._lim(10.)
    self._start(lim10 - 5, 10.)
    for _ in range(200):
      _advance(self)
      self._rx(self._meas_msg(lim10 - 5))
      self.assertTrue(self._tx(self._angle_msg(lim10 - 5)))
    self._set_speed(30.)
    self._set_meas(lim10 - 5)
    self.assertFalse(self._tx(self._angle_msg(lim10 - 5)))

  def test_drift_never_passes_the_limit(self):
    # closed loop: the wheel follows every target that passes; a target drifting at the jerk step goes no further
    # than the limit, and blocked frames never let it restart beyond it (review R-1)
    v = 21.
    lim, step = self._lim(v), self._step(v)
    self._start(0, v)
    target = wheel = 0
    for _ in range(300):
      target += step - 1
      _advance(self)
      if self._tx(self._angle_msg(target)):
        wheel = target
      else:
        target = wheel
      self._set_meas(wheel)
    self.assertLessEqual(wheel, lim)
    self.assertGreater(wheel, lim - step)

  def test_stale_or_invalid_measured_angle(self):
    self._start(100)
    self.safety.set_timer(1_000_000 + 50_000)
    self.assertTrue(self._tx(self._angle_msg(100)))
    self.safety.set_timer(1_000_000 + 50_001)
    self.assertFalse(self._tx(self._angle_msg(100)))
    self.assertTrue(self._tx(self._angle_msg(0, False, False)))
    # a 0x14A with a bad checksum fails its RX check: it neither refreshes nor moves the measured angle
    self._set_meas(500, checksum_ok=False)
    self.safety.set_controls_allowed(True)
    self.assertFalse(self._tx(self._angle_msg(500)))
    self._set_meas(500)
    self.safety.set_controls_allowed(True)
    self.assertTrue(self._tx(self._angle_msg(0, False, False)))
    self.assertTrue(self._tx(self._angle_msg(500)))

  def test_sender_at_its_clamp_passes(self):
    # openpilot's own sender asked for more than its clamp, with the wheel at the last target: panda must pass every frame
    from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
    for v in (3., 10., 15., 20., 30., 40.):
      for sign in (1., -1.):
        self._start(0, v)
        sender, meas = self._sender(), 0
        desired = sign * 1.2 * self._std(v)   # op degrees; raw = -10 x deg
        for i in range(600):
          raw, req = sender.update(True, desired, -meas / 10., v, True, 0.0, cam.ENGAGE_S)
          _advance(self)
          self.assertTrue(self._tx(self._sender_msg(raw, req)), (v, i, raw))
          meas = raw
          self._set_meas(meas)
        self.assertGreater(abs(raw), 0.98 * self._alim(v) * 10, v)   # it reached the clamp

  def test_sender_through_an_override_passes(self):
    # build 0x15 never yields: the sender keeps sending DRIVE with the plan as the target while the driver turns the wheel away
    # at 350 deg/s, holds it there (past panda's 3.6 m/s^2 angle too) and unwinds after the release; panda passes every frame
    from opendbc.sunnypilot.car.honda import meps_angle_mode as cam
    for v in (2.2, 10., 20.):
      self._start(0, v)
      sender, wheel, plan = self._sender(), 0., 0.5 * self._alim(v)
      for i in range(1000):
        pressed = 100 <= i < 400
        if pressed:
          wheel = min(wheel + 3.5, 450.)                  # the driver turns away
        elif i < 600:
          wheel *= 0.98                                   # released: the driver unwinds
        else:
          wheel += 0.2 * (sender.out_angle - wheel)       # the wheel follows the target
        self._set_meas(int(-10 * wheel))
        raw, req = sender.update(True, plan, wheel, v, True, 0., cam.ENGAGE_FADE_S)
        _advance(self)
        self.assertTrue(req)
        self.assertTrue(self._tx(self._sender_msg(raw, req)), (v, i, raw, wheel))
      self.assertAlmostEqual(raw / -10., plan, delta=0.06)   # still the plan after the release

  def test_yield_frames_are_blocked(self):
    # build 0x15 never sends YIELD (byte 2 = 0x0C): panda blocks it, with or without lateral, any target, in the middle of a
    # DRIVE stream too; the next DRIVE frame then has to start from the wheel again
    v = 10.
    step = self._step(v)
    self.safety.set_controls_allowed(False)
    for target in (0, step, -step, 123):
      self.assertFalse(self._tx(self._v3_msg(target, 0x0C)), target)
    self._start(0, v)
    for target in (0, step, -step, 2 * step, self._lim(v)):
      self.assertFalse(self._tx(self._v3_msg(target, 0x0C)), target)
    self._start(0, v)
    self.assertTrue(self._tx(self._v3_msg(0, 0x4C)))
    self.assertTrue(self._tx(self._v3_msg(step, 0x4C)))
    self.assertFalse(self._tx(self._v3_msg(step, 0x0C)))         # YIELD in the stream: even at the last target
    self.assertFalse(self._tx(self._v3_msg(0, 0x0C)))            # even at the wheel
    self.assertTrue(self._tx(self._v3_msg(0, 0x0D)))             # STANDBY resets, then DRIVE from the wheel passes
    self.assertTrue(self._tx(self._v3_msg(0, 0x4C)))

  def test_first_target_window_is_the_recent_wheel_samples(self):
    # from the wheel = within one step of any of the last 6 0x14A samples (the standard's inactive check window)
    v = 21.
    step = self._step(v)
    self._start(0, v)
    for meas in (0, 30, 60, 90, 120, 150):      # wheel moving 3 deg per sample
      self._rx(self._meas_msg(meas))
    for target, ok in ((-step, True), (150 + step, True), (75, True), (-step - 1, False), (150 + step + 1, False)):
      self.assertTrue(self._tx(self._angle_msg(0, False, False)))
      self.assertEqual(self._tx(self._angle_msg(target)), ok, target)

  def test_sender_engage_with_the_wheel_moving(self):
    # review Q-1: the request rises while the wheel is turning; openpilot sees the angle 1-2 frames late (carState is
    # 10-20 ms older than the newest 0x14A). After 0.3 s the wheel follows what passes. Every frame must pass.
    for v in (10., 20., 30.):
      for rate in (20., 60.):
        for lag in (1, 2):
          self._start(0, v)
          sender, recent, wheel = self._sender(), [0.] * 3, 0.
          for i in range(130):
            if i < 30:
              wheel += rate * 0.01
            recent = [wheel] + recent[:2]
            # one 0x14A per 10 ms frame, as on the car
            self._rx(self._meas_msg(round(10 * wheel)))
            raw, req = sender.update(True, 0., recent[lag], v, True, rate if i < 30 else 0., 0.)
            _advance(self)
            self.assertTrue(self._tx(self._sender_msg(raw, req)), (v, rate, lag, i))
            if i >= 30:
              wheel = raw / -10.

  def test_sender_waits_for_the_wheel_inside_the_limit(self):
    # review Q-2: engaging in a tight turn with the wheel beyond the 3.6 m/s^2 angle: openpilot holds the request
    # down (STANDBY frames, which pass) until the wheel comes inside, then engages at the wheel
    for v, start in ((8., 180.), (7., 230.), (12., 80.)):
      lim = self._std(v)
      start = max(start, 1.05 * lim)          # beyond the limit in this class's units (unchanged for 0x14A)
      self.assertGreater(start, lim)
      self._start(0, v)
      sender, wheel, engaged = self._sender(), start, False
      for i in range(400):
        wheel = max(wheel - 0.5, 0.5 * lim)     # the driver unwinds at 50 deg/s
        self._set_meas(int(-10 * wheel))
        raw, req = sender.update(True, 0.5 * lim, wheel, v, True, -50., 0.)
        _advance(self)
        self.assertTrue(self._tx(self._sender_msg(raw, req)), (v, i, wheel, raw))
        if req:
          self.assertLessEqual(abs(raw) / 10., lim + 0.06)
        else:
          self.assertGreater(wheel, lim)
        engaged = engaged or req
      self.assertTrue(engaged)

  def test_protocol_v2_frames_are_blocked(self):
    # protocol v2 (request + payload bit, byte 3 MODE / AUTH) is retired: never allowed, even at the wheel with lateral on
    def frame(target, request, payload, byte3):
      values = {"STEER_TORQUE": target, "STEER_TORQUE_REQUEST": request, "SET_ME_X00": 0x20 if payload else 0, "SET_ME_X00_2": byte3}
      return self.packer.make_can_msg_safety("STEERING_CONTROL", self.STEER_BUS, values)
    for b3 in (0x01, 0x71, 0xF1, 0x00):
      self._start(0, 21.)
      self.assertFalse(self._tx(frame(0, True, True, b3)), hex(b3))            # v2 angle frame at the wheel
      self.assertFalse(self._tx(frame(0, True, False, b3)), hex(b3))           # request alone
      self.assertEqual(self._tx(frame(0, False, False, b3)), b3 == 0, hex(b3))   # v2 idle: only with byte 3 zero

  def test_no_measured_angle_after_init(self):
    self.safety.set_timer(1_000_000)
    self.safety.set_controls_allowed(True)
    self._set_speed(10.)
    self.assertFalse(self._tx(self._angle_msg(0)))

  def test_limit_numbers(self):
    # the published limits through the firmware VGR map: 31.5 deg at 20 m/s (published 31.8), 18.2 at 30 (18.4),
    # 390 at 5 (341); the 500 deg published cap is 578.4 linear
    # then scaled by the car-to-car spread (1 + 0.00049 v^2) / (1 + 0.00062 v^2): -4 % at 20 m/s, -7.5 % at 30
    self.assertEqual(self._lim(21.), 302)
    self.assertEqual(self._lim(31.), 168)
    self.assertEqual(self._lim(6.), 3889)
    self.assertEqual(self._lim(2.), 5783)                # 578.3 deg at 1 m/s, just under the 578.4 cap

  def test_limit_above_the_table(self):
    # past the linear table's last knot (80 m/s at panda speed) the limit continues as 1/v^2 from it
    for v in (85., 101.):
      lim = self._lim(v)
      self._start(lim, v)
      self.assertTrue(self._tx(self._angle_msg(lim)), (v, lim))
      self.assertFalse(self._tx(self._angle_msg(lim + 1)), (v, lim))

  def test_published_angle_never_feeds(self):
    # the column's 0x14A (the display angle) never stands in for 0x6A2, fresh or not
    self._start(0, 10.)
    for _ in range(6):
      self._rx(self.packer.make_can_msg_safety("STEERING_SENSORS", self.PT_BUS, {"STEER_ANGLE": -90.}))
    self.assertFalse(self._tx(self._angle_msg(900)))
    self.assertTrue(self._tx(self._angle_msg(0, False, False)))
    self.safety.set_timer(1_000_000 + 50_001)
    for _ in range(6):
      self._rx(self.packer.make_can_msg_safety("STEERING_SENSORS", self.PT_BUS, {"STEER_ANGLE": 0.}))
    self.assertFalse(self._tx(self._angle_msg(0)))      # 0x6A2 is stale; a fresh 0x14A does not help

  def test_angle_bit_needs_the_linear_angle(self):
    # with the angle bit, 0x6A2 is an RX check: a bad checksum fails it
    self.assertTrue(self._rx(self._lin_msg(0)))
    self.assertFalse(self._rx(self._lin_msg(0, corrupt=True)))


class TestHondaBoschRdxLinearAngleSafety(_HondaAngleSetup, _HondaAngleStandardTests, HondaPcmEnableBase, TestHondaBoschAltBrakeSafetyBase):
  """
    RDX 3G (TJB) on the linear-angle EPS build 0x15: the Clarity 0xE4 angle frame and rules on Bosch. The EPS has no
    0x14A, so 0x6A2 EPS_LINEAR_ANGLE on the powertrain bus is an RX check and the only measured angle, linear from the
    start; the 3.6 m/s^2 angle is the standard vehicle model at the on-center ratio. Every Bosch alt-brake test still runs.
  """
  DBC = "acura_rdx_2020_can_generated"
  PROFILE = ANGLE_PROFILES[HONDA_CAR.ACURA_RDX_3G]
  SAFETY_MODEL = CarParams.SafetyModel.hondaBosch
  SAFETY_PARAM = HondaSafetyFlags.ALT_BRAKE
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  ANGLE_MAX_CAN = 5785
  JUMP = TestHondaNidecClarityAngleSafety.JUMP

  def _raw_e4(self, target, b2, byte3=0):
    # built raw: Bosch's STEERING_CONTROL has no signal for the retired payload bit (byte 2 bit 5)
    from opendbc.car.honda.hondacan import honda_checksum
    t = target & 0xFFFF
    dat = bytearray([t >> 8, t & 0xFF, b2, byte3, 0])
    dat[4] = honda_checksum(0xE4, None, dat)
    return libsafety_py.make_CANPacket(0xE4, self.STEER_BUS, bytes(dat))

  def _angle_msg(self, target, request=True, payload=True, byte3=0):
    return self._raw_e4(target, TestHondaNidecClarityAngleSafety._b2(request, payload), byte3)

  def _v3_msg(self, target, b2):
    return self._raw_e4(target, b2)

  def _lin_msg(self, raw, corrupt=False):
    # EPS_LINEAR_ANGLE, built raw (not every platform DBC has it): bytes 0-1 linear, 2-3 published, counter in byte 7
    from opendbc.car.honda.hondacan import honda_checksum
    self._lin_counter = (getattr(self, "_lin_counter", -1) + 1) & 3
    w = raw & 0xFFFF
    dat = bytearray([w >> 8, w & 0xFF, w >> 8, w & 0xFF, 0, 0, 1, self._lin_counter << 4])
    dat[7] |= honda_checksum(0x6A2, None, dat) ^ (0x01 if corrupt else 0)
    return libsafety_py.make_CANPacket(0x6A2, self.PT_BUS, bytes(dat))

  def _set_meas(self, raw, checksum_ok=True):
    for _ in range(6):
      self._rx(self._lin_msg(raw, corrupt=not checksum_ok))

  def _meas_msg(self, raw):
    return self._lin_msg(raw)

  _set_speed = TestHondaNidecClarityAngleSafety._set_speed
  _start = TestHondaNidecClarityAngleSafety._start
  _lim = TestHondaNidecClarityAngleSafety._lim

  def _std(self, v_ms):
    # the vehicle-model 3.6 m/s^2 angle, deg (lateral.h get_angle_from_curvature), capped at 578.4
    return vm_angle_limit(v_ms, self.PROFILE)

  def _step(self, v_ms):
    s = max(v_ms - 1., 1.)
    return int(min(self._std(s) * 10 / 100., float(np.interp(s, *self.JUMP))) + 1)

  test_angle_frames_need_lateral = TestHondaNidecClarityAngleSafety.test_angle_frames_need_lateral
  test_inactive_frame_is_standby_or_zero = TestHondaNidecClarityAngleSafety.test_inactive_frame_is_standby_or_zero
  test_first_target_within_one_step_of_the_wheel = TestHondaNidecClarityAngleSafety.test_first_target_within_one_step_of_the_wheel
  test_step_limit_by_speed = TestHondaNidecClarityAngleSafety.test_step_limit_by_speed
  test_lateral_accel_limit = TestHondaNidecClarityAngleSafety.test_lateral_accel_limit
  test_held_target_as_the_limit_shrinks = TestHondaNidecClarityAngleSafety.test_held_target_as_the_limit_shrinks
  test_drift_never_passes_the_limit = TestHondaNidecClarityAngleSafety.test_drift_never_passes_the_limit
  test_stale_or_invalid_measured_angle = TestHondaNidecClarityAngleSafety.test_stale_or_invalid_measured_angle
  test_first_target_window_is_the_recent_wheel_samples = TestHondaNidecClarityAngleSafety.test_first_target_window_is_the_recent_wheel_samples
  test_no_measured_angle_after_init = TestHondaNidecClarityAngleSafety.test_no_measured_angle_after_init

  def test_protocol_v2_frames_are_blocked(self):
    # protocol v2 (request + payload bit, byte 3 MODE / AUTH) is retired: never allowed, even at the wheel with lateral on
    for b3 in (0x01, 0x81, 0xF1, 0x00):
      self._start(0, 21.)
      self.assertFalse(self._tx(self._raw_e4(0, 0xA0, b3)), hex(b3))
      self.assertFalse(self._tx(self._raw_e4(0, 0x80, b3)), hex(b3))
      self.assertEqual(self._tx(self._raw_e4(0, 0x00, b3)), b3 == 0, hex(b3))

  def test_limit_numbers(self):
    # row 1 (CR-V 5G measured model, shared with the RDX and Insight): 29.2 deg at 20 m/s, 16.9 at 30, 96.0 at 10; capped at 578.4
    self.assertEqual(self._lim(21.), 293)
    self.assertEqual(self._lim(31.), 169)
    self.assertEqual(self._lim(11.), 961)
    self.assertEqual(self._lim(2.), 5785)

  def test_jerk_step_is_the_standard_rate(self):
    self.assertEqual(self._step(21.), 3)   # row 1: the 29.2 deg 3.6 m/s^2 angle per second at panda speed 20, 0.29 deg/frame
    self.assertEqual(self._step(3.), 41)

  def test_other_angle_messages_do_not_feed(self):
    # neither the column sensor 0x156 nor a 0x14A (which this EPS never sends) stands in for 0x6A2
    from opendbc.car.honda.hondacan import honda_checksum
    dat = bytearray(8)
    dat[7] = honda_checksum(0x14A, None, dat)
    for msg in (self.packer.make_can_msg_safety("STEERING_SENSORS", self.PT_BUS, {"STEER_ANGLE": -10.}),
                libsafety_py.make_CANPacket(0x14A, self.PT_BUS, bytes(dat))):
      self._start(0, 10.)
      self.safety.set_timer(1_000_000 + 50_001)
      for _ in range(6):
        self._rx(msg)
      self.assertFalse(self._tx(self._angle_msg(0)))

  def test_profile_without_a_row_never_steers(self):
    # Bosch angle mode is always a profile: profile 0 has no row there (all of 1..7 are allocated)
    for profile in (0,):
      self.safety.set_current_safety_param_sp(HondaSafetyFlagsSP.MEPS_ANGLE | (profile << ANGLE_PROFILE_SHIFT))
      self.safety.set_safety_hooks(self.SAFETY_MODEL, self.SAFETY_PARAM)
      self.safety.init_tests()
      self._start(0, 10.)
      self.assertFalse(self._tx(self._angle_msg(0)), profile)
      self.assertTrue(self._tx(self._angle_msg(0, False, False)), profile)

  def test_angle_bit_needs_the_linear_angle(self):
    # with the angle bit, 0x6A2 is an RX check: a bad checksum fails it
    self.assertTrue(self._rx(self._lin_msg(0)))
    self.assertFalse(self._rx(self._lin_msg(0, corrupt=True)))


class TestHondaNidecProfileAngleSafety(_HondaAngleSetup, _HondaAngleStandardTests, TestHondaNidecPcmSafety):
  """
    A Nidec platform on a linear-angle profile: the same rule as the Bosch RDX row (0x6A2 the RX check, the vehicle
    model), on the Nidec hooks. Uses the RDX row as the example profile. Every Nidec PCM test still runs.
  """
  PROFILE = ANGLE_PROFILES[HONDA_CAR.ACURA_RDX_3G]
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  ANGLE_MAX_CAN = 5785
  JUMP = TestHondaNidecClarityAngleSafety.JUMP
  _angle_msg = TestHondaBoschRdxLinearAngleSafety._angle_msg
  _raw_e4 = TestHondaBoschRdxLinearAngleSafety._raw_e4
  _v3_msg = TestHondaBoschRdxLinearAngleSafety._v3_msg
  _lin_msg = TestHondaBoschRdxLinearAngleSafety._lin_msg
  _set_meas = TestHondaBoschRdxLinearAngleSafety._set_meas
  _meas_msg = TestHondaBoschRdxLinearAngleSafety._meas_msg
  _set_speed = TestHondaBoschRdxLinearAngleSafety._set_speed
  _start = TestHondaBoschRdxLinearAngleSafety._start
  _lim = TestHondaBoschRdxLinearAngleSafety._lim
  _std = TestHondaBoschRdxLinearAngleSafety._std
  _step = TestHondaBoschRdxLinearAngleSafety._step
  test_angle_frames_need_lateral = TestHondaBoschRdxLinearAngleSafety.test_angle_frames_need_lateral
  test_inactive_frame_is_standby_or_zero = TestHondaBoschRdxLinearAngleSafety.test_inactive_frame_is_standby_or_zero
  test_first_target_within_one_step_of_the_wheel = TestHondaBoschRdxLinearAngleSafety.test_first_target_within_one_step_of_the_wheel
  test_step_limit_by_speed = TestHondaBoschRdxLinearAngleSafety.test_step_limit_by_speed
  test_lateral_accel_limit = TestHondaBoschRdxLinearAngleSafety.test_lateral_accel_limit
  test_drift_never_passes_the_limit = TestHondaBoschRdxLinearAngleSafety.test_drift_never_passes_the_limit
  test_stale_or_invalid_measured_angle = TestHondaBoschRdxLinearAngleSafety.test_stale_or_invalid_measured_angle
  test_no_measured_angle_after_init = TestHondaBoschRdxLinearAngleSafety.test_no_measured_angle_after_init
  test_limit_numbers = TestHondaBoschRdxLinearAngleSafety.test_limit_numbers
  test_other_angle_messages_do_not_feed = TestHondaBoschRdxLinearAngleSafety.test_other_angle_messages_do_not_feed
  test_angle_bit_needs_the_linear_angle = TestHondaBoschRdxLinearAngleSafety.test_angle_bit_needs_the_linear_angle


class TestHondaNidecCivicLinearAngleSafety(TestHondaNidecProfileAngleSafety):
  """
    Civic (Nidec, 2016-18: TBA-A030, TEG-A010) on the SH-2A linear-angle EPS build 0x15, its own row 2 (on-center ratio
    14.99 from paramsd on 16 TEG routes). Every Nidec PCM test still runs.
  """
  DBC = "honda_civic_touring_2016_can_generated"
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_CIVIC]
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)

  def test_limit_numbers(self):
    # row 2 (measured understeer, 11-23): 24.5 deg at 20 m/s, 12.9 at 30, 86.9 at 10; capped at 578.4 deg
    self.assertEqual(self.PROFILE.index, 2)
    self.assertEqual(self._lim(21.), 246)
    self.assertEqual(self._lim(31.), 130)
    self.assertEqual(self._lim(11.), 870)
    self.assertEqual(self._lim(2.), 5785)


class _HondaBoschSh2aLinearAngleBase(_HondaAngleSetup, _HondaAngleStandardTests, HondaPcmEnableBase, TestHondaBoschSafetyBase):
  """The RDX row's rules (TestHondaBoschRdxLinearAngleSafety) on the standard Bosch hooks (no alt brake)."""
  ANGLE_MAX_CAN = 5785
  JUMP = TestHondaNidecClarityAngleSafety.JUMP
  LIMITS = ()   # (speed m/s, panda limit 0.1 deg) for the row
  for _n in ("_angle_msg", "_raw_e4", "_v3_msg", "_lin_msg", "_set_meas", "_meas_msg", "_set_speed", "_start", "_lim", "_std", "_step",
             "test_angle_frames_need_lateral", "test_inactive_frame_is_standby_or_zero", "test_first_target_within_one_step_of_the_wheel",
             "test_step_limit_by_speed", "test_lateral_accel_limit", "test_held_target_as_the_limit_shrinks",
             "test_drift_never_passes_the_limit", "test_stale_or_invalid_measured_angle",
             "test_first_target_window_is_the_recent_wheel_samples", "test_no_measured_angle_after_init",
             "test_protocol_v2_frames_are_blocked", "test_other_angle_messages_do_not_feed", "test_angle_bit_needs_the_linear_angle"):
    locals()[_n] = getattr(TestHondaBoschRdxLinearAngleSafety, _n)
  del _n

  def test_limit_numbers(self):
    for v, lim in self.LIMITS:
      self.assertEqual(self._lim(v), lim, v)
    self.assertEqual(self._lim(2.), 5785)

  def test_profile_without_a_row_never_steers(self):
    # Bosch angle mode is always a profile: profile 0 has no row there (all of 1..7 are allocated)
    for profile in (0,):
      self.safety.set_current_safety_param_sp(HondaSafetyFlagsSP.MEPS_ANGLE | (profile << ANGLE_PROFILE_SHIFT))
      self.safety.set_safety_hooks(self.SAFETY_MODEL, self.SAFETY_PARAM)
      self.safety.init_tests()
      self._start(0, 10.)
      self.assertFalse(self._tx(self._angle_msg(0)), profile)
      self.assertTrue(self._tx(self._angle_msg(0, False, False)), profile)


class TestHondaBoschCivicLinearAngleSafety(_HondaBoschSh2aLinearAngleBase):
  """Civic Bosch (TGG-A120, TBA-C020, TBA-C120) on build 0x15, row 3 (its own measured model: 16.0 paramsd, K_us 0.00068 - 1 sigma)."""
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_CIVIC_BOSCH]
  SAFETY_MODEL = CarParams.SafetyModel.hondaBosch
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  LIMITS = ((21., 279), (31., 156), (11., 945))


class TestHondaBoschCrv5gLinearAngleSafety(_HondaBoschSh2aLinearAngleBase):
  """CR-V 5G (TLA-A040, TLA-A220) on build 0x15, row 1 (its own measured model, shared by the RDX and the Insight)."""
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_CRV_5G]
  SAFETY_MODEL = CarParams.SafetyModel.hondaBosch
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  LIMITS = ((21., 293), (31., 169), (11., 961))


class TestHondaBoschInsightLinearAngleSafety(_HondaBoschSh2aLinearAngleBase):
  """Insight (TXM-A040) on build 0x15, row 1 (the CR-V's measured model; the Insight's own 17.66/-0.00074 is 0.91-1.00 of it)."""
  DBC = "honda_insight_ex_2019_can_generated"
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_INSIGHT]
  SAFETY_MODEL = CarParams.SafetyModel.hondaBosch
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  LIMITS = ((21., 293), (31., 169), (11., 961))


class TestHondaNidecFitAngleSafety(_HondaAngleSetup, _HondaAngleStandardTests, TestHondaNidecPcmAltSafety):
  """
    Fit (T5R-C030) on angle-profile row 7 (PROVISIONAL: its CarSpecs model, no Fit routes): the profile rule (0x6A2 the RX
    check, the vehicle model) on the Nidec hooks with alt SCM messages. Every Nidec alt PCM test still runs.
  """
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_FIT]
  SAFETY_PARAM = HondaSafetyFlags.NIDEC_ALT
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  ANGLE_MAX_CAN = 5785
  JUMP = TestHondaNidecClarityAngleSafety.JUMP
  _angle_msg = TestHondaBoschRdxLinearAngleSafety._angle_msg
  _raw_e4 = TestHondaBoschRdxLinearAngleSafety._raw_e4
  _v3_msg = TestHondaBoschRdxLinearAngleSafety._v3_msg
  _lin_msg = TestHondaBoschRdxLinearAngleSafety._lin_msg
  _set_meas = TestHondaBoschRdxLinearAngleSafety._set_meas
  _meas_msg = TestHondaBoschRdxLinearAngleSafety._meas_msg
  _set_speed = TestHondaBoschRdxLinearAngleSafety._set_speed
  _start = TestHondaBoschRdxLinearAngleSafety._start
  _lim = TestHondaBoschRdxLinearAngleSafety._lim
  _std = TestHondaBoschRdxLinearAngleSafety._std
  _step = TestHondaBoschRdxLinearAngleSafety._step
  test_angle_frames_need_lateral = TestHondaBoschRdxLinearAngleSafety.test_angle_frames_need_lateral
  test_inactive_frame_is_standby_or_zero = TestHondaBoschRdxLinearAngleSafety.test_inactive_frame_is_standby_or_zero
  test_first_target_within_one_step_of_the_wheel = TestHondaBoschRdxLinearAngleSafety.test_first_target_within_one_step_of_the_wheel
  test_step_limit_by_speed = TestHondaBoschRdxLinearAngleSafety.test_step_limit_by_speed
  test_lateral_accel_limit = TestHondaBoschRdxLinearAngleSafety.test_lateral_accel_limit
  test_drift_never_passes_the_limit = TestHondaBoschRdxLinearAngleSafety.test_drift_never_passes_the_limit
  test_stale_or_invalid_measured_angle = TestHondaBoschRdxLinearAngleSafety.test_stale_or_invalid_measured_angle
  test_no_measured_angle_after_init = TestHondaBoschRdxLinearAngleSafety.test_no_measured_angle_after_init
  test_other_angle_messages_do_not_feed = TestHondaBoschRdxLinearAngleSafety.test_other_angle_messages_do_not_feed
  test_angle_bit_needs_the_linear_angle = TestHondaBoschRdxLinearAngleSafety.test_angle_bit_needs_the_linear_angle

  def test_limit_numbers(self):
    # row 7 = the Fit's own model: 3.6 m/s^2 angle at speed - 1 m/s, 0.1 deg, +1 (panda's rounding), capped at 578.4 deg
    for v in (6., 11., 21., 31., 41.):
      self.assertEqual(self._lim(v), int(vm_angle_limit(v - 1., self.PROFILE) * 10 + 1), v)
    self.assertEqual(self._lim(2.), 5785)


class TestHondaNidecRidgelineAngleSafety(TestHondaNidecProfileAngleSafety):
  """
    Profile 5 (HONDA_RIDGELINE, V850 T6Z-A110 angle build 0x15): the profile rule on the Nidec hooks with the Ridgeline row
  """
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_RIDGELINE]
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  LIMITS = {21.: 383, 31.: 220, 11.: 1266, 2.: 5785}

  def test_limit_numbers(self):
    # row 5 (measured: SR 18.01, wheelbase 3.18, slip -0.00075; 3.0 + g x roll = 3.59 m/s^2): 38.3 deg at 20 m/s, 21.9 at 30, 126.6 at 10; capped at 578.4 deg
    self.assertEqual(self.PROFILE, ANGLE_PROFILES[HONDA_CAR.HONDA_RIDGELINE])
    for v, lim in self.LIMITS.items():
      self.assertEqual(self._lim(v), lim, v)
      self.assertAlmostEqual(self._lim(v) / 10., min(self._std(v - 1.), 578.4), delta=0.15)


class TestHondaNidecPilotAngleSafety(TestHondaNidecRidgelineAngleSafety):
  """
    Profile 6 (HONDA_PILOT, V850 TG7-A070 angle build 0x15; measured geometry from one public route)
  """
  PROFILE = ANGLE_PROFILES[HONDA_CAR.HONDA_PILOT]
  SP_PARAM = HondaSafetyFlagsSP.MEPS_ANGLE | safety_param_bits(PROFILE)
  LIMITS = {21.: 388, 31.: 248, 11.: 1148, 2.: 5785}

  def test_limit_numbers(self):
    # row 6 (measured: SR 17.47, wheelbase 2.82, slip -0.001329; 3.59 m/s^2): 38.8 deg at 20 m/s, 24.7 at 30, 114.8 at 10; capped at 578.4 deg
    self.assertEqual(self.PROFILE, ANGLE_PROFILES[HONDA_CAR.HONDA_PILOT])
    for v, lim in self.LIMITS.items():
      self.assertEqual(self._lim(v), lim, v)
      self.assertAlmostEqual(self._lim(v) / 10., min(self._std(v - 1.), 578.4), delta=0.15)


class TestClarityInterceptorBrakeGuard(unittest.TestCase):
  FLAGS = HondaSafetyFlagsSP.CLARITY_INTERCEPTOR_BRAKE | HondaSafetyFlagsSP.NIDEC_HYBRID | HondaSafetyFlagsSP.GAS_INTERCEPTOR

  def setUp(self):
    self.safety = libsafety_py.libsafety
    self.packer = CANPackerSafety("honda_clarity_hybrid_2018_can_generated")
    self.configure(self.FLAGS)

  def configure(self, sp_flags, flags=0):
    self.safety.set_current_safety_param_sp(sp_flags)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, flags)
    self.safety.init_tests()
    self.safety.set_controls_allowed(True)

  def pedal(self, bus=0, length=6):
    self.safety.safety_rx_hook(libsafety_py.make_CANPacket(0x201, bus, bytes(length)))

  def packet(self, standard=0, hybrid=0, *, bus=0, aeb=False):
    return self.packer.make_can_msg_safety("BRAKE_COMMAND", bus, {"COMPUTER_BRAKE": standard, "COMPUTER_BRAKE_HYBRID": hybrid,
                                                                  "AEB_REQ_1": int(aeb)})

  def test_separate_fields_and_permissions(self):
    self.pedal()
    for allowed, gas in ((True, False), (True, True), (False, False)):
      self.safety.set_controls_allowed(allowed)
      self.safety.set_gas_pressed_prev(gas)
      for standard in (0, 1, 254, 255, 256, 320, 1023):
        for hybrid in (0, 1, 255, 256, 319, 320, 321, 1023):
          expected = standard <= 255 and hybrid <= 320 if allowed and not gas else standard == hybrid == 0
          with self.subTest(allowed=allowed, gas=gas, standard=standard, hybrid=hybrid):
            self.assertEqual(self.safety.safety_tx_hook(self.packet(standard, hybrid)), expected)

  def test_requires_qualified_pedal_rx_after_every_init(self):
    for _ in range(2):
      self.configure(self.FLAGS)
      self.pedal(bus=2)
      self.pedal(length=8)
      self.assertFalse(self.safety.safety_tx_hook(self.packet(hybrid=256)))
      self.assertTrue(self.safety.safety_tx_hook(self.packet(hybrid=255)))
      self.pedal()
      self.assertTrue(self.safety.safety_tx_hook(self.packet(hybrid=320)))

  def test_invalid_configurations(self):
    for sp, param in ((self.FLAGS & ~HondaSafetyFlagsSP.GAS_INTERCEPTOR, 0),
                      (self.FLAGS & ~HondaSafetyFlagsSP.NIDEC_HYBRID, 0),
                      (HondaSafetyFlagsSP.CLARITY_INTERCEPTOR_BRAKE, 0),
                      (self.FLAGS | HondaSafetyFlagsSP.GAS_INTERCEPTOR_THRESHOLD_512, 0),
                      (self.FLAGS | HondaSafetyFlagsSP.STOCK_LONGITUDINAL, 0),
                      (self.FLAGS, HondaSafetyFlags.NIDEC_ALT), (self.FLAGS, HondaSafetyFlags.RLX_STEER_BRIDGE)):
      with self.subTest(sp=sp, param=param):
        self.configure(sp, param)
        self.pedal()
        self.assertFalse(self.safety.safety_tx_hook(self.packet(0, 256)))
        self.assertFalse(self.safety.safety_tx_hook(self.packet(256, 0)))
    # Other hybrid Hondas with a pedal retain the existing hybrid limit.
    self.configure(self.FLAGS & ~HondaSafetyFlagsSP.CLARITY_INTERCEPTOR_BRAKE)
    self.pedal()
    self.assertTrue(self.safety.safety_tx_hook(self.packet(hybrid=255)))
    self.assertFalse(self.safety.safety_tx_hook(self.packet(hybrid=256)))

  def test_stock_aeb_compares_last_transmitted_hybrid_brake(self):
    self.pedal()
    self.assertTrue(self.safety.safety_tx_hook(self.packet(10, 319)))
    self.assertFalse(self.safety.safety_tx_hook(self.packet(256, 700)))
    for stock, forward in ((318, False), (319, True), (200, True)):
      self.assertTrue(self.safety.safety_rx_hook(self.packet(0, stock, bus=2, aeb=True)))
      self.assertEqual(self.safety.get_honda_fwd_brake(), forward)
      if forward:
        self.assertFalse(self.safety.safety_tx_hook(self.packet()))
        self.assertFalse(self.safety.safety_tx_hook(self.packet(0, 320)))
    self.assertTrue(self.safety.safety_rx_hook(self.packet(bus=2)))
    self.assertFalse(self.safety.get_honda_fwd_brake())
    self.assertTrue(self.safety.safety_tx_hook(self.packet(0, 320)))

  def test_stock_aeb_rx_forward_and_host_tx_sequence(self):
    def check_camera(camera, brake, aeb, destination):
      msg = camera.make_can_msg_safety("BRAKE_COMMAND", 2, {"COMPUTER_BRAKE_HYBRID": brake, "AEB_REQ_1": int(aeb)})
      self.assertTrue(self.safety.safety_rx_hook(msg))
      self.assertEqual(self.safety.safety_fwd_hook(2, msg.addr), destination)

    for takeover_brake in (200, 201):
      with self.subTest(takeover_brake=takeover_brake):
        self.configure(self.FLAGS)
        self.pedal()
        # Independent camera counter: host brake transmissions must not advance it.
        camera = CANPackerSafety("honda_clarity_hybrid_2018_can_generated")

        self.assertTrue(self.safety.safety_tx_hook(self.packet(hybrid=200)))
        check_camera(camera, 80, True, -1)  # Valid RX, but weaker than the host: do not forward to bus 0.
        for tick in (1, 2, 3):
          self.safety.set_timer(tick * 20_000)
          self.assertTrue(self.safety.safety_tx_hook(self.packet(hybrid=200)))  # No intervening camera RX.

        check_camera(camera, takeover_brake, True, 0)
        self.assertFalse(self.safety.safety_tx_hook(self.packet(hybrid=200)))
        check_camera(camera, 80, True, 0)  # Once forwarded, the camera keeps priority through weaker requests.
        self.assertFalse(self.safety.safety_tx_hook(self.packet(hybrid=200)))
        check_camera(camera, 0, False, -1)
        self.assertTrue(self.safety.safety_tx_hook(self.packet(hybrid=200)))


class TestClarityAngleWithPedalAndRlx(unittest.TestCase):
  """The angle bit next to the other Clarity / Nidec options: the interceptor brake calibration still qualifies with it
  (its exact sunnypilot-param match masks the angle bit and the profile row), pedal + angle install both RX checks, and the
  RLX steer-bus bridge never enables the angle rule."""
  BRAKE_FLAGS = HondaSafetyFlagsSP.CLARITY_INTERCEPTOR_BRAKE | HondaSafetyFlagsSP.NIDEC_HYBRID | HondaSafetyFlagsSP.GAS_INTERCEPTOR

  def setUp(self):
    self.safety = libsafety_py.libsafety
    self.packer = CANPackerSafety("honda_clarity_hybrid_2018_can_generated")

  def tearDown(self):
    self.safety.set_current_safety_param_sp(0)

  def configure(self, sp_flags, flags=0):
    self.safety.set_current_safety_param_sp(sp_flags)
    self.safety.set_safety_hooks(CarParams.SafetyModel.hondaNidec, flags)
    self.safety.init_tests()
    self.safety.set_controls_allowed(True)

  def pedal(self):
    self.safety.safety_rx_hook(libsafety_py.make_CANPacket(0x201, 0, bytes(6)))

  def brake(self, hybrid):
    return self.packer.make_can_msg_safety("BRAKE_COMMAND", 0, {"COMPUTER_BRAKE": 0, "COMPUTER_BRAKE_HYBRID": hybrid})

  def steer(self, target, steering=True):
    # protocol v3: DRIVE 0x4C while steering, STANDBY 0x0D otherwise; the request bit and byte 3 stay 0
    b2 = 0x4C if steering else 0x0D
    values = {"STEER_TORQUE": target, "STEER_TORQUE_REQUEST": 0, "SET_ME_X00": b2 & 0x7F, "SET_ME_X00_2": 0}
    return self.packer.make_can_msg_safety("STEERING_CONTROL", 0, values)

  def torque(self, target):
    return self.packer.make_can_msg_safety("STEERING_CONTROL", 0, {"STEER_TORQUE": target, "STEER_TORQUE_REQUEST": 1})

  def meas(self, raw):
    for _ in range(6):
      self.safety.safety_rx_hook(self.packer.make_can_msg_safety("EPS_LINEAR_ANGLE", 0, {"LINEAR_ANGLE": -raw / 10., "PUBLISHED_ANGLE": -raw / 10.}))

  def test_interceptor_brake_calibration_qualifies_with_the_angle_bit(self):
    for sp in (self.BRAKE_FLAGS, self.BRAKE_FLAGS | HondaSafetyFlagsSP.MEPS_ANGLE,
               self.BRAKE_FLAGS | HondaSafetyFlagsSP.MEPS_ANGLE | (3 << ANGLE_PROFILE_SHIFT)):
      with self.subTest(sp=sp):
        self.configure(sp)
        self.pedal()
        self.assertTrue(self.safety.safety_tx_hook(self.brake(320)))       # the Clarity pedal calibration's hybrid limit
        self.assertFalse(self.safety.safety_tx_hook(self.brake(321)))

  def test_pedal_and_angle_together(self):
    self.configure(self.BRAKE_FLAGS | HondaSafetyFlagsSP.MEPS_ANGLE)
    self.safety.set_timer(1_000_000)
    self.assertFalse(self.safety.safety_tx_hook(self.steer(0)))            # the angle rule is on: no 0x6A2 yet, no steering
    self.assertTrue(self.safety.safety_tx_hook(self.steer(0, False)))
    self.assertFalse(self.safety.safety_tx_hook(self.torque(100)))         # a torque word on an angle car
    self.meas(0)
    self.safety.set_controls_allowed(True)
    self.assertTrue(self.safety.safety_tx_hook(self.steer(0)))
    # the interceptor's driver-gas detection still works next to the angle RX check (0x201: two 16-bit gas readings)
    self.assertFalse(self.safety.get_gas_interceptor_prev())
    self.safety.safety_rx_hook(libsafety_py.make_CANPacket(0x201, 0, bytes([0x02, 0x58, 0x02, 0x58, 0, 0])))   # 600, 600
    self.assertTrue(self.safety.get_gas_interceptor_prev())

  def test_angle_rule_in_every_nidec_rx_layout(self):
    # common / alternate SCM messages (NIDEC_ALT), with and without the pedal: the angle rule is on and 0x6A2 (an RX
    # check in all four) gates it
    for param in (0, HondaSafetyFlags.NIDEC_ALT):
      for sp in (HondaSafetyFlagsSP.NIDEC_HYBRID, HondaSafetyFlagsSP.NIDEC_HYBRID | HondaSafetyFlagsSP.GAS_INTERCEPTOR):
        with self.subTest(param=param, sp=sp):
          self.configure(sp | HondaSafetyFlagsSP.MEPS_ANGLE, param)
          self.safety.set_timer(1_000_000)
          self.assertFalse(self.safety.safety_tx_hook(self.steer(0)))         # no measured angle yet: no steering
          self.assertFalse(self.safety.safety_tx_hook(self.torque(100)))      # a torque word on an angle car
          self.meas(0)
          self.safety.set_controls_allowed(True)
          self.assertTrue(self.safety.safety_tx_hook(self.steer(0, False)))
          self.assertTrue(self.safety.safety_tx_hook(self.steer(0)))

  def test_rlx_bridge_never_enables_the_angle_rule(self):
    self.configure(HondaSafetyFlagsSP.MEPS_ANGLE, HondaSafetyFlags.RLX_STEER_BRIDGE)
    self.assertTrue(self.safety.safety_tx_hook(self.torque(100)))             # the torque rule: a torque word passes
    self.assertFalse(self.safety.safety_tx_hook(self.steer(0)))               # and the angle marker never does

  def test_angle_bit_without_lateral_blocks_a_center_target(self):
    self.configure(HondaSafetyFlagsSP.NIDEC_HYBRID | HondaSafetyFlagsSP.MEPS_ANGLE)
    self.safety.set_controls_allowed(False)
    self.assertFalse(self.safety.safety_tx_hook(self.steer(0)))            # "steer to center" is not "no torque"
    self.assertTrue(self.safety.safety_tx_hook(self.steer(0, False)))
    self.configure(HondaSafetyFlagsSP.NIDEC_HYBRID)                         # without the bit: the torque rule (bytes 0-1 only)
    self.safety.set_controls_allowed(False)
    self.assertTrue(self.safety.safety_tx_hook(self.torque(0)))
    self.assertFalse(self.safety.safety_tx_hook(self.steer(0)))            # but never the v3 angle marker


class TestHondaBoschAngleOnlyOnTheClassicBus(unittest.TestCase):
  """The fleet's Bosch cars use the classic harness (powertrain on bus 1). The angle bit on a radarless or CAN FD config never
  enables the angle rule: the torque rule stays, and it never passes the v3 angle marker."""

  def setUp(self):
    self.safety = libsafety_py.libsafety

  def tearDown(self):
    self.safety.set_current_safety_param_sp(0)

  def e4(self, target, b2, request=0):
    from opendbc.car.honda.hondacan import honda_checksum
    t = target & 0xFFFF
    dat = bytearray([t >> 8, t & 0xFF, b2 | (request << 7), 0, 0])
    dat[4] = honda_checksum(0xE4, None, dat)
    return libsafety_py.make_CANPacket(0xE4, 0, bytes(dat))

  def test_angle_bit_on_radarless_and_can_fd_keeps_the_torque_rule(self):
    for param in (HondaSafetyFlags.RADARLESS, HondaSafetyFlags.BOSCH_CANFD):
      with self.subTest(param=param):
        self.safety.set_current_safety_param_sp(HondaSafetyFlagsSP.MEPS_ANGLE | (3 << ANGLE_PROFILE_SHIFT))
        self.safety.set_safety_hooks(CarParams.SafetyModel.hondaBosch, param)
        self.safety.init_tests()
        self.safety.set_controls_allowed(True)
        self.assertTrue(self.safety.safety_tx_hook(self.e4(100, 0, request=1)))     # the torque rule: a torque word passes
        self.assertFalse(self.safety.safety_tx_hook(self.e4(0, 0x4C)))              # and never the v3 angle marker
        self.assertFalse(self.safety.safety_tx_hook(self.e4(0, 0x0D)))


if __name__ == "__main__":
  unittest.main()
