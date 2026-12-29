"""Simulated PineVoice on a pseudo-terminal: bootloader protocol or console."""
import os, pty, sys, struct, hashlib, zlib, tty, select, re
mode, image, link, journal = sys.argv[1:5]
flash = bytearray(open(image,'rb').read())
m, s = pty.openpty(); tty.setraw(s); tty.setraw(m)
if os.path.lexists(link): os.unlink(link)
os.symlink(os.ttyname(s), link)
J=open(journal,'a',buffering=1)
buf=bytearray()
def w(b):
    while b:
        n=os.write(m,b); b=b[n:]
def fill(n):
    while len(buf)<n:
        d=os.read(m,65536); buf.extend(d)
ok=lambda d=None: w(b'OK' if d is None else b'OK'+struct.pack('<H',len(d))+d)
gain={1:0,2:0,3:0}
regs={0x20055408:1,0x20055410:2,0x20055418:3}
dropped=not os.environ.get('DROP_FIRST'); mute=os.environ.get('NO_REPLY')
print('ready',flush=True)
while True:
    fill(1)
    if mode=='console':
        i=buf.find(b'\n')
        if i<0: fill(len(buf)+1); continue
        line=bytes(buf[:i]).strip().decode('latin1'); del buf[:i+1]
        w(b'[E] codec_input.c _aui_recv 133\r\n'*3)
        if line and not dropped: dropped=True; continue
        if mute: continue
        q=re.fullmatch(r'p (0x[0-9a-f]+) 1 4',line)
        if q and int(q[1],16) in regs:
            v=(512+gain[regs[int(q[1],16)]]*2)&0x1ff; w(f'0x0x{int(q[1],16):08x}: {v<<13:08x}\r\n'.encode())
        g=re.fullmatch(r'micgain digital (\d) (-?\d+)',line)
        if g: gain[int(g[1])]=int(g[2]); J.write(line+'\n')
        elif line=='micgain' and os.environ.get('GARBLE'): w(b'mic d c_aui_recvh1 re 133g:0x2\r\n')
        elif line=='micgain':
            for c in (1,2,3):
                v=(512+gain[c]*2)&0x1ff
                w(f'mic d ch{c} reg:0x2005540{c} ---> 0x{v<<13:08x} -> (13->21):0x{v:x}, 0x{v&0xff:x}\r\n'.encode())
        continue
    c=buf[0]
    if c==0x42 and (fill(2) or buf[1:2]==b'O'):   # BOUFFALOLAB5555RESET + 2 bytes
        fill(22); del buf[:22]; J.write('usbreset\n'); continue
    if c==0x55:
        n=0
        while buf and buf[0]==0x55: del buf[0]; n+=1
        while select.select([m],[],[],0.05)[0]:
            buf.extend(os.read(m,65536))
            while buf and buf[0]==0x55: del buf[0]
        w(b'OK'); continue
    fill(4); n=buf[2]|buf[3]<<8; fill(4+n); body=bytes(buf[4:4+n]); ck=buf[1]; del buf[:4+n]
    J.write(f'cmd {c:02x} len {n}'+(f' {struct.unpack("<I",body[:4])[0]:#x}' if c in(0x30,0x31,0x32) else '')+'\n')
    if c in (0x40,0x43,0x80): J.write('FUSE WRITE!\n'); w(b'FL\x01\x00'); continue
    if c==0x10: ok(bytes.fromhex('01000000000000000000000000000000')+bytes(8))
    elif c==0x36: ok(bytes.fromhex('ef601880'))
    elif c==0x42: mac=b'\x22'*6; ok(mac+struct.pack('<I',zlib.crc32(mac)))
    elif c==0x32: a,l=struct.unpack('<II',body); ok(bytes(flash[a:a+l]))
    elif c==0x30: a,e=struct.unpack('<II',body); flash[a:e+1]=b'\xff'*(e+1-a); ok()
    elif c==0x31: a=struct.unpack('<I',body[:4])[0]; flash[a:a+n-4]=body[4:]; ok()
    elif False: pass
    elif c==0x3e: a,l=struct.unpack('<II',body); (flash.__setitem__(a+5,(0x5A if flash[a+5]!=0x5A or os.environ.get('HIT') else 0x5B)) or os.environ.__setitem__('HIT','1') if os.environ.get('CORRUPT') else None); ok(hashlib.sha256(flash[a:a+l]).digest())
    elif c in (0x22,0x3a,0x3b,0x60,0x61,0x50,0x23): ok()
    elif c==0x21: ok(); open(image,'wb').write(flash)
    else: J.write('UNKNOWN\n'); w(b'FL\x01\x00')
