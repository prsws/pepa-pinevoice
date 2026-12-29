import os
try:
    import serial
except ImportError:
    serial=None
if serial and os.environ.get('FAKE_PORT'):
    from serial import serialposix
    for n in ('_update_rts_state','_update_dtr_state'): setattr(serialposix.Serial,n,lambda self: None)
    from serial.tools import list_ports, list_ports_common
    def comports(*a,**k):
        p=list_ports_common.ListPortInfo('/dev/null'); p.device=os.environ['FAKE_PORT']; p.vid=p.pid=0xFFFF
        p.product=os.environ['FAKE_NAME']; p.manufacturer=''; p.description=p.product; p.hwid='USB VID:PID=FFFF:FFFF SER=1'
        return [p]
    list_ports.comports=comports
