"""Losslessly decode source PNG sRGB to a float32 linear EXR (no exposure/tint)."""
import ctypes,os
from pathlib import Path
import numpy as np
from PIL import Image

def convert(source,destination):
    dll=Path(r'D:\Falcor9-Benchmarks\ssat-unit-energy-restir-s3a3\20261207T223747784168Z\runtime-falcor\FreeImage.dll')
    with os.add_dll_directory(str(dll.parent)):lib=ctypes.CDLL(str(dll))
    lib.FreeImage_AllocateT.restype=ctypes.c_void_p
    lib.FreeImage_AllocateT.argtypes=[ctypes.c_int]*7
    lib.FreeImage_GetBits.restype=ctypes.c_void_p;lib.FreeImage_GetBits.argtypes=[ctypes.c_void_p]
    lib.FreeImage_Save.restype=ctypes.c_int;lib.FreeImage_Save.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int]
    lib.FreeImage_Unload.argtypes=[ctypes.c_void_p]
    lib.FreeImage_GetFIFFromFilename.argtypes=[ctypes.c_char_p]
    s=np.asarray(Image.open(source).convert('RGB'),dtype='f8')/255
    x=np.where(s<=.04045,s/12.92,((s+.055)/1.055)**2.4).astype('f4')
    h,w,_=x.shape
    x=np.concatenate((x,np.ones((h,w,1),dtype='f4')),axis=2)
    # Vision's bundled EXR loader supports RGBA; avoid its faulty RGB-only branch.
    b=lib.FreeImage_AllocateT(12,w,h,128,0,0,0);assert b
    try:
        data=np.ascontiguousarray(x[::-1]);ctypes.memmove(lib.FreeImage_GetBits(b),data.ctypes.data,data.nbytes)
        filename=os.fsencode(destination)
        assert lib.FreeImage_Save(lib.FreeImage_GetFIFFromFilename(filename),b,filename,1)
    finally:lib.FreeImage_Unload(b)
