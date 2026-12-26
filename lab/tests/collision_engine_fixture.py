import ctypes as C, struct, pathlib, math, os, tempfile, sys
def make_bsp(path):
    l=[b'']*17
    l[0]=b'{\n"classname" "worldspawn"\n}\x00'
    l[1]=struct.pack('<64sii',b'test_floor',0,1)
    planes=[(1,0,0,1024),(-1,0,0,1024),(0,1,0,1024),(0,-1,0,1024),(0,0,1,0),(0,0,-1,64)]
    l[2]=b''.join(struct.pack('<4f',*p) for p in planes)
    l[3]=struct.pack('<9i',4,-1,-2,-1024,-1024,-64,1024,1024,1024)
    l[4]=b''.join(struct.pack('<12i',0,0,-1024,-1024,-64,1024,1024,1024,0,0,i,1) for i in range(2))
    l[6]=struct.pack('<2i',0,0)
    l[7]=struct.pack('<6f4i',-1024,-1024,-64,1024,1024,1024,0,0,0,1)
    l[8]=struct.pack('<3i',0,6,0)
    l[9]=b''.join(struct.pack('<2i',i,0) for i in range(6))
    off=144; header=b'IBSP'+struct.pack('<i',46); body=b''
    for lump in l:
        header+=struct.pack('<2i',off,len(lump)); body+=lump;off+=len(lump)
    pathlib.Path(path).write_bytes(header+body)
def world(path):
    a=C.CDLL(path)
    F=C.POINTER(C.c_float)
    a.qsim_load_map.argtypes=[C.c_char_p];a.qsim_load_map.restype=C.c_int
    a.qsim_error.restype=C.c_char_p
    a.qsim_create.argtypes=[C.c_int];a.qsim_create.restype=C.c_int
    a.qsim_reset.argtypes=[C.c_int,F,F,C.c_float]
    a.qsim_step.argtypes=[C.c_int,C.POINTER(C.c_byte),F,C.c_int]
    a.qsim_get.argtypes=[C.c_int,F]
    a.qsim_body_collision.argtypes=[C.c_int]
    a.qsim_body_step_reverse.argtypes=[C.c_int]
    a.qsim_snap.argtypes=[C.c_int]
    a.qsim_body_ducked.argtypes=[C.c_int];a.qsim_body_ducked.restype=C.c_int
    return a
def sim(a, positions, angles, moves, ticks, enabled=True, velocities=None, reverse=False):
    a.qsim_body_collision(int(enabled));a.qsim_body_step_reverse(int(reverse));assert a.qsim_create(2)==2
    a.qsim_snap(0)
    for i,pos in enumerate(positions):
        a.qsim_reset(i,(C.c_float*3)(*pos),(C.c_float*3)(*(velocities[i] if velocities else (0,0,0))),angles[2*i+1])
    result=[]
    for _ in range(ticks):
        a.qsim_step(2,(C.c_byte*6)(*moves),(C.c_float*4)(*angles),8)
        s=(C.c_float*16)();a.qsim_get(2,s)
        result.append(tuple(s))
    return result
def overlap(s):
    return abs(s[0]-s[8])<29.999 and abs(s[1]-s[9])<29.999 and abs(s[2]-s[10])<55.999
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as td:
        bsp=td+'/fixture.bsp';make_bsp(bsp);a=world(sys.argv[1])
        assert a.qsim_load_map(os.fsencode(bsp))==0, a.qsim_error()
        cases=[
        ('head-on', [(-100,0,24.125),(100,0,24.125)], [0,0,0,180],[127,0,0,127,0,0],100),
        ('oblique', [(-100,0,24.125),(0,-100,24.125)],[0,0,0,90],[127,0,0,127,0,0],100),
        ('stationary body', [(-100,0,24.125),(0,0,24.125)],[0,0,0,0],[127,0,0,0,0,0],100),
        ('high-speed crossing', [(-45,0,24.125),(45,0,24.125)],[0,0,0,180],[127,0,0,127,0,0],20),
        ('separated parallel', [(-100,-50,24.125),(-100,50,24.125)],[0,0,0,0],[127,0,0,127,0,0],100),
        ]
        for name,p,ang,m,n in cases:
            vel=((320,0,0),(-320,0,0)) if name=='high-speed crossing' else None
            un=sim(a,p,ang,m,n,False,vel);on=sim(a,p,ang,m,n,True,vel)
            print(name, sum(map(overlap,un)),sum(map(overlap,on)),on[-1])
            assert not any(map(overlap,on)),name
            if name!='separated parallel':assert any(map(overlap,un)),name
            else:assert on==un,name
            assert on==sim(a,p,ang,m,n,True,vel),name+' determinism'
            rev=sim(a,p,ang,m,n,True,vel,True)
            assert not any(map(overlap,rev)),name+' reversed order'
            if name=='separated parallel':assert rev==on
        print('PASS: blocked contacts, unchanged no-contact trace, deterministic repeats')
