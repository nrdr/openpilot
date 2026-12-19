import io
import pickle
import struct
import sys
import time
from pathlib import Path

from openpilot.common.file_chunker import get_manifest_path, open_file_chunked
from openpilot.common.hardware import AGNOS
from openpilot.common.hardware.usb import CHESTNUT_USB_PRODUCT, USB_DEVICES_PATH, is_chestnut_usb_id

MODELS_DIR = Path(__file__).resolve().parent / 'models'


def modeld_pkl_path(chestnut: bool):
  prefix = 'big_' if chestnut else ''
  return MODELS_DIR / f'{prefix}driving_tinygrad.pkl'

def load_oob(path, chestnut=False):
  from tinygrad import Context
  device = 'USB+AMD:LLVM' if chestnut else 'QCOM' if AGNOS else 'METAL' if sys.platform == 'darwin' else 'CPU:LLVM'
  with Context(DEV=device):
    if Path(path).is_file():
      from tinygrad_repo.examples.openpilot.helpers import load_pickle
      return load_pickle(path, out_of_band=True)

    # Chunk streams cannot be mapped by Tensor(path). The same persistent IDs
    # reference byte ranges in a single allocation after the opcode stream.
    from tinygrad.device import Buffer, Device
    with open_file_chunked(str(path)) as stream:
      opcodes = stream.read(struct.unpack('<q', stream.read(8))[0])
      data = stream.read()
    buffers = Buffer(Device.DEFAULT, len(data), initial_value=data)
    unpickler = pickle.Unpickler(io.BytesIO(opcodes))
    unpickler.persistent_load = lambda pid: buffers.view(*pid)
    return unpickler.load()

def chestnut_present() -> bool:
  for d in USB_DEVICES_PATH.glob("*"):
    try:
      usb_id = (int((d / "idVendor").read_text(), 16), int((d / "idProduct").read_text(), 16))
      product = (d / "product").read_text().strip()
      if is_chestnut_usb_id(*usb_id) and product == CHESTNUT_USB_PRODUCT:
        return True
    except Exception:
      pass
  return False

def wait_for_chestnut(timeout: float = 10.) -> None:
  # the cable is detected before chestnut enumerates
  st = time.monotonic()
  while not chestnut_present():
    if time.monotonic() - st > timeout:
      raise TimeoutError("chestnut did not enumerate")
    time.sleep(0.1)

def chestnut_compiled() -> bool:
  path = modeld_pkl_path(chestnut=True)
  return (path.is_file() or Path(get_manifest_path(path)).is_file()) and all(
    (MODELS_DIR / f'big_driving_warp_{size}_tinygrad.pkl').is_file() for size in ('1344x760', '1928x1208'))
