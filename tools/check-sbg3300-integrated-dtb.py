#!/usr/bin/env python3
"""Minimal read-only DTB verifier for observed SBG3300 topology."""
import struct, sys
from pathlib import Path
def parse(data):
    h=struct.unpack_from(">10I",data,0)
    assert h[0]==0xd00dfeed and h[1]==len(data)
    st,strings,ss,sl=h[2],h[3],h[8],h[9]
    names=data[strings:strings+ss]; pos=st; stack=[];nodes={};current=""
    while pos<st+sl:
        token,=struct.unpack_from(">I",data,pos);pos+=4
        if token==1:
            end=data.index(b"\0",pos)
            name=data[pos:end].decode(); pos=(end+4)&~3
            current=(stack[-1].rstrip("/") if stack else "")+"/"+name
            stack.append(current); nodes[current]={}
        elif token==2:stack.pop()
        elif token==3:
            n,k=struct.unpack_from(">II",data,pos);pos+=8
            name=names[k:names.index(b"\0",k)].decode()
            nodes[stack[-1]][name]=data[pos:pos+n]
            pos=(pos+n+3)&~3
        elif token==4:pass
        elif token==9:break
        else:raise ValueError("Unknown token "+str(token))
    return nodes
def get(nodes,path,key):
    return nodes["/"+path.strip("/")][key]
def text(nodes,path,key):
    return get(nodes,path,key).split(b"\0",1)[0].decode()
def cell(nodes,path,key):
    data=get(nodes,path,key)
    return struct.unpack(">"+("I"*(len(data)//4)),data)
d=parse(Path(sys.argv[1]).read_bytes())
base="soc/mdio@107000b0/mdio@1/switch@1e"
assert text(d,base,"compatible")=="brcm,bcm53125"
assert cell(d,base,"reg")==(30,)
assert cell(d,base,"dsa,member")==(1,0)
for i,name in ((1,"lan4"),(2,"lan3"),(3,"lan2"),(4,"lan1")):
    assert text(d,base+"/ports/port@"+str(i),"label")==name
assert text(d,"soc/switch@10700000/ports/port@3","label")=="wan"
assert text(d,"soc/switch@10700000/ports/port@6","label")=="extsw"
nand_paths=("soc/nand@10000200","soc/nand-controller@10000200")
assert any("/"+p in d and text(d,p,"status")=="disabled" for p in nand_paths)
for p in ("usb-phy@10002700","usb@10002500","usb@10002600","pcie@106e0000"):
    assert text(d,"soc/"+p,"status")=="okay",p
print("PASS SBG3300 integrated DTB shape; runtime unverified")
