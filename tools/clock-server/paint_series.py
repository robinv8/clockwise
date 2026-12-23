"""Original Mini Time collection. Build lossless 64px Canvas files without image dependencies."""
import argparse
import hashlib
import json
from math import cos, sin, pi
from pathlib import Path
from random import Random

from make_clock_themes import Pixels, Theme, rgb
from custom_themes import MAX_THEME_BYTES, _png_dimensions

GROUPS = {
    '像素山河': '暮色山湖 薄荷海岸 落日余晖 深蓝星夜 雪山清晨 紫藤花谷',
    '城市漫游': '东京夜巷 雨夜便利店 海边列车 港湾大桥 夕照电车',
    '治愈时光': '壁炉木屋 窗边小猫 田园风车 柚子温泉 雨天手冲',
    '宇宙幻想': '银河漫游 月面基地 星环旅客 极光营地 火星登陆',
    '复古游戏': '云上冒险 口袋花园 霓虹街机 极速公路 深海寻宝',
    '极简设计': '日晷 留白翻页 包豪斯 几何潮汐'
}
WHITE, GOLD, CORAL, INK, BLUE = 'fff4d0','ffbb56','ff6053','19152f','453878'


def blend(a,b,u):
    return bytes(round(x+(y-x)*u) for x,y in zip(rgb(a),rgb(b))).hex()


class Art(Pixels):
    def dot(self,x,y,c):
        self.rect(round(x), round(y), 1, 1, c)

    def line(self,x,y,X,Y,c):
        n=max(abs(X-x),abs(Y-y),1)
        for i in range(n+1):
            self.dot(x+(X-x)*i/n,y+(Y-y)*i/n,c)

    def sky(self,y0,y1,c1,c2):
        for y in range(y0,y1+1):
            self.rect(0,y,64,1,blend(c1,c2,(y-y0)/(y1-y0)))

    def star(self,x,y,c):
        self.rect(x-1,y,3,1,c)
        self.rect(x,y-2,1,5,c)
        self.dot(x,y,'ffffff')

    def pine(self,x,y,h,c):
        self.rect(x,y-h,1,h,c)
        for i in range(1,h-1):
            r=int(i*.26*(.6 if i%4==0 else 1))
            self.rect(x-r,y-h+i,r*2+1,1,c)

    def oval(self,x,y,w,h,c):
        for j in range(-h,h+1):
            r=round(w*(1-(j/h)**2)**.5)
            self.rect(x-r,y+j,r*2+1,1,c)

    def patch(self,x,y,w,h):
        a=Art(w,h)
        a.rows=[row[x*3:(x+w)*3] for row in self.rows[y:y+h]]
        return a


def base(name,bg,fg=WHITE,y=18):
    t=Theme(name,bg)
    t.art=Art(background=bg)
    t.time(8,y,fg,bg)
    return t


def animate(t,box,draw,n=6,step=300,solar=False):
    frames=[]
    for i in range(n):
        frame=t.art.patch(*box)
        draw(frame,i)
        frames.append(frame)
    t.animation(*box[:2],frames,step,1000)
    if solar:
        t.data['loop'][-1]['solar']=True


def stars(a,rng,n,top=21,bottom=49):
    for _ in range(n):
        a.dot(rng.randrange(64),rng.randrange(top,bottom),rng.choice([WHITE,'91b5ef','f79cca']))


def twinkle(t,x,y):
    def draw(a,i):
        if i in (1,5): a.dot(3,3,WHITE)
        if 2<=i<=4: a.star(3,3,WHITE)
        if i==3:
            for j in (0,6): a.dot(j,3,GOLD)
    animate(t,(x-3,y-3,7,7),draw,8,340)


def glints(t,x,y,w,c):
    def draw(a,i):
        for j in range(10):
            a.rect((j*13+i*(1+j%2))%w,j*7%9,1+(j+i)%5,1,c)
    animate(t,(x,y,w,9),draw,8,380)


def peaks(a,points,col,facet,snow=None):
    for (x,y),(xx,yy) in zip(points,points[1:]):
        for i in range(x,xx):
            top=round(y+(yy-y)*(i-x)/(xx-x))
            a.rect(i,top,1,64,col if yy<y else facet)
            if snow and top<=39:
                a.rect(i,top,1,1+int((40-top)*.4)+(i*7%3),snow)


def valley(name,k):
    bg,edge,near,high,water,glow=[
        ('453675','241e49','574678','b0709c','615596','ffb9a0'),
        ('116473','103650','227483','45adab','31aba4','bcffe4'),
        ('682b54','2c193e','753853','b85562','a73c59','ff9d53'),
        ('101b49','0a1234','243571','4b5da1','233678','8b9bea'),
        ('345383','123454','4475a7','8aaadc','599ccd','c2f9ff'),
        ('533675','281844','5e4589','bd75b3','584693','ffbfdd')][k]
    t=base(name,bg)
    a=t.art
    rng=Random(700+k)
    for x in [2,61]: a.star(x,9+k%4,glow)
    # In each scene the light source follows a different arc behind the landscape.
    dawn,day,dusk,night=[
        ('b466a5','609ae0','9955ac','181746'),
        ('7abdb7','32adb6','e18c83','104267'),
        ('c36960','489dbf','bc3861','402353'),
        ('6a609c','465ab5','533984','090d39'),
        ('b397b4','4a94da','dd7081','25416d'),
        ('ab64ba','847bd4','ab4697','371853')][k]
    def sky(f,i):
        top=(dawn,day,dusk,night)[i]
        end=('ffdfa4',blend(glow,'ecfcff',.7),glow,blend(near,glow,.25))[i]
        f.sky(0,19,top,end)
        x=[41,21,32,40,12,44][k]+(-6,3,0,-3)[i]
        y=[12,7,12,8][i]
        if i==3:
            stars(f,Random(8+k),24,1,15)
            f.star(12 if x>20 else 49,5,WHITE)
        r=5 if i==3 else [7,5,9,5,5,6][k]
        f.disk(x,y,r,WHITE if i!=2 else 'ffda78')
        if i==3 and k!=3:
            for j in range(1,14):
                half=round(max(0,25-(j-6)**2)**.5)
                f.rect(x+2-half,j,half*2+1,1,blend(top,end,j/19))
        if i!=3:
            for j in (2,22,50):
                if abs(j+5-x)<r+4:continue
                yy=3+(j*5+k)%9
                f.rect(j,yy,12,1,end)
                f.rect(j+3,yy-1,5,1,end)
            if k in (0,1,5):
                for j in (0,1):
                    xx=10+21*(k==1)+5*j
                    f.line(xx,7-j*2,xx+1,8-j*2,edge)
                    f.line(xx+1,8-j*2,xx+3,6-j*2,edge)
        for xx in range(64):
            h=max(0,round(4+2*sin(xx*.31+k)+3*cos(xx*.13+k)))
            if k==4:h=max(h,int(18-abs(xx-32)*.88))
            if k in (1,2):h=max(0,h-5)
            if k==0:h=int(13*abs(xx-38)/39+2*sin(xx*.4))
            f.rect(xx,20-h,1,h,high if xx<32 else near)
            if k==4 and h>9:
                f.rect(xx,20-h,1,h-9+xx%3,WHITE if xx<32 else 'a4dcff')
            if k in (0,3,5):
                ridge=int(abs(xx-38)*.22+sin(xx*.2+k))
                f.rect(xx,20-ridge,1,ridge,near)
            if k==2 and i==2 and abs(xx-x)<8:
                for yy in (13,16,18):f.dot(xx,yy,top)
        if k==5:
            for xx in range(0,19,2):
                h=(3*xx+2)%9+2
                f.rect(xx,0,2,h,near)
                f.rect(xx,h//2,1,h//2,'eb9bfc')
                f.dot(xx,h,'ffd2f9')
    animate(t,(0,21,64,20),sky,4,15000,True)
    a.sky(41,63,blend(glow,water,.46),water)
    for _ in range(39):
        a.rect(rng.randrange(64),rng.randrange(42,63),rng.randrange(1,6),1,rng.choice([water,glow,near]))
    if k==1:
        for x in range(64):
            h=round(54+3*sin(.12*x))
            a.rect(x,h,1,16,'ffc78e')
            a.rect(x,h,1,2,WHITE)
        for x in (5,58):
            a.line(x,61,x+2,41,edge)
            for j in range(-8,10,3):
                a.line(x+2,41,x+2+j,42+abs(j)//3,edge)
                a.line(x+2,42,x+2+j,43+abs(j)//2,edge)
        a.line(33,43,33,49,edge)
        for i in range(5):a.rect(34,43+i,i+1,1,WHITE)
        a.rect(30,49,10,1,edge)
    elif k==2:
        for j in (6,54):
            a.rect(j,44,2,19,edge)
        for x in range(64):
            a.dot(x,44+round(7*sin(pi*(x-6)/48)),edge)
        a.rect(0,53,64,2,edge)
        for j in range(1,64,4):a.dot(j,52,GOLD)
    elif k==5:
        for x in range(64):
            h=int(52+4*sin(x*.08))
            a.rect(x,h,1,64,near)
            for y in range(h,64,4):
                a.rect(x,y+rng.randrange(2),1,2,rng.choice(['ec9bff','8747cb',edge]))
        a.line(0,42,13,51,edge)
        a.line(0,44,15,51,edge)
        for x in range(1,22,2):
            y=43+x//3
            a.rect(x,y,2,rng.randrange(3,8),high)
            a.dot(x,y+2,'facbff')
    else:
        for x in range(64):
            h=max(0,round(14-min(x,64-x)*.7+3*sin(.2*x)))
            if h:
                a.rect(x,64-h,1,h,edge)
                if x%4==0:a.pine(x,65-h,min(24-h,rng.randrange(5,15)),edge)
        if k==3:
            a.rect(9,48,8,6,'583665')
            a.rect(11,49,4,3,GOLD)
            for j in range(6):a.rect(13-j,43+j,2*j+1,1,edge)
    if k==0:
        for x in [2,7,14,50,57,62]:a.pine(x,56+min(x,64-x)//3,14-min(x,64-x)//2,edge)
    if k==4:
        for x in (5,13,51,60):
            a.pine(x,59,16,edge)
            for y in (47,51,55):a.rect(x-1,y,3,1,WHITE)
    width=[15,12,14,12,11,12][k]
    glints(t,[33,15,25,33,18,37][k],43 if k in (1,2,5) else 46,width,WHITE)
    return t

def city(name,k):
    rng=Random(k+32)
    bg,light,accent,dark=[
        ('241845','fa83aa','34ebef','150f31'),
        ('102945','78cbc9','ff7857','121933'),
        ('174674','8aede5','ffe9a2','1d3458'),
        ('3a2765','ff8064','ffcd66','1a1745'),
        ('652e47','ffbf64','ffdd93','27152b')][k]
    t=base(name,bg,accent)
    a=t.art
    a.sky(20,48,bg,light)
    a.disk(41 if k!=3 else 32,32,7,WHITE)
    if k in (0,1,3):
        for x in range(0,64,5):
            y=rng.randrange(30,43)
            a.rect(x,y,5,20,BLUE)
            a.rect(x,y,4,20,blend(bg,light,.42))
            for j in range(y+2,45,3):a.rect(x+1,j,2,1,rng.choice((accent,bg)))
    if k==0:
        a.rect(0,49,64,15,dark)
        for side in (0,1):
            for j in range(4):
                x=(j*6 if not side else 57-j*6)
                y=21+j*5
                a.rect(x,y,8,59-j*2-y,blend(dark,bg,j*.24))
                a.rect(x+2,y,1,57-j*2-y,light if side else accent)
                a.rect(x+3,y+3,5,14,accent if side else 'fc3768')
                for b in range(3):
                    a.rect(x+4,y+4+b*4,3,1,WHITE)
                    a.rect(x+5,y+5+b*4,1,2,WHITE)
                a.rect(x,51-j,6,4,'df3856')
                a.rect(x+1,52-j,4,2,GOLD)
        for j in range(28):
            a.rect(rng.randrange(64),rng.randrange(57,64),rng.randrange(1,5),1,rng.choice([light,BLUE,accent]))
        a.line(0,21,42,32,dark)
        a.line(24,32,63,24,dark)
        a.rect(33,48,2,8,dark)
        a.oval(33,48,5,2,CORAL)
        a.rect(28,49,11,1,light)
        twinkle(t,17,32)
    elif k==1:
        a.rect(0,48,64,16,dark)
        a.rect(6,33,51,22,'795069')
        a.rect(9,40,45,13,'f59554')
        for j in range(10,53,6):
            a.rect(j,41,5,10,WHITE)
            a.rect(j,46,5,1,'b57857')
            a.rect(j,49,5,2,GOLD)
        for yy,c in enumerate([dark,accent,WHITE,'20ada4',GOLD,WHITE,dark]):
            a.rect(4,32+yy,55,1,c)
        a.rect(29,40,8,14,dark)
        a.rect(30,41,6,12,light)
        a.rect(28,54,11,1,WHITE)
        for j in range(34):a.rect(rng.randrange(7,54),rng.randrange(56,64),rng.randrange(2,7),1,rng.choice([BLUE,light,'885674']))
        def rain(f,i):
            for j in range(17):
                f.rect((j*13+3)%52,(j*7+2*i)%10,1,2,'a2d8ff')
        animate(t,(6,21,52,10),rain,5,160)
    elif k in (2,4):
        a.sky(39,56,'369bae' if k==2 else 'f18153',dark)
        for j in range(26):a.rect(rng.randrange(64),rng.randrange(39,47),rng.randrange(1,8),1,accent)
        a.rect(0,56,64,8,dark)
        for j in range(0,64,5):a.rect(j,58,3,2,light)
        for j in (8,51):
            a.rect(j,23,2,35,dark)
            a.rect(j-3,25,8,1,dark)
        a.line(0,23,29,29,dark)
        a.line(29,29,63,23,dark)
        def train(f,i):
            for x in range(-24,80,24):
                x+=3*i
                f.rect(x,1,23,11,WHITE if k==2 else 'b83e38')
                f.rect(x+2,0,18,1,dark)
                f.rect(x,8,23,2,'10988e' if k==2 else GOLD)
                for j in (1,6,11,18):
                    f.rect(x+j,3,4,4,'1f4968' if k==2 else 'ffb75b')
                    f.rect(x+j,3,3,1,light)
                f.rect(x+16,2,1,10,dark)
        animate(t,(0,43,64,13),train,8,200)
        if k==4:
            for x in (1,53):
                a.rect(x,31,9,25,dark)
                a.rect(x+2,34,4,5,GOLD)
                a.rect(x,30,9,2,INK)
            a.rect(0,56,64,1,WHITE)
            a.rect(0,57,64,2,dark)
    else:
        a.sky(46,63,'c44d75',dark)
        for j in range(48):
            a.rect(rng.randrange(64),rng.randrange(47,64),3,1,rng.choice([light,dark,BLUE]))
        for x in (12,48):
            a.rect(x,25,3,29,dark)
            a.rect(x+1,26,1,19,light)
            a.rect(x,25,3,1,CORAL)
        for x in range(64):
            y=round(26+12*abs(sin((x-13)*pi/36)))
            a.dot(x,y,dark)
            if x%3==0:a.rect(x,y,1,44-y,dark)
        a.rect(0,43,64,3,dark)
        def cars(f,i):
            for x in range(-8,64,8):f.rect(x+i,0,2,1,GOLD)
        animate(t,(0,43,64,1),cars,8,180)
        glints(t,20,53,25,light)
    return t


def home(name,k):
    bg=['482432','30335e','20586b','2d324b','382234'][k]
    t=base(name,bg)
    a=t.art
    rng=Random(95+k)
    if k==0:
        for j in range(21,64,5):
            for x in range(-6 if j%2 else 0,64,12):
                a.rect(x,j,11,4,rng.choice(['8c4135','6f3132','ac503c']))
        a.rect(9,27,46,34,'422335')
        a.rect(13,30,38,28,'210f24')
        a.rect(6,24,52,4,'bb6538')
        a.rect(5,23,54,2,GOLD)
        a.rect(4,59,56,4,'bf5b39')
        for x in (17,44):
            a.rect(x,19,3,4,'568769')
            a.disk(x+1,20,1,'b7ce75')
        def flame(f,i):
            for x,s in ((7,8),(15,14),(23,10)):
                h=s+[1,4,2,0,-2,0][(i+x)%6]
                for j in range(h):
                    r=int((h-j)**.5*1.6)
                    cx=round(x+sin(i+j*.38)*j*.17)
                    f.rect(cx-r,19-j,2*r+1,1,CORAL)
                    if j<h*.77:f.rect(cx-r+2,19-j,2*r-3,1,GOLD)
                    if j<h*.4:f.rect(cx-1,19-j,3,1,WHITE)
            for j in range(6):f.dot((5*j+2*i)%30,(j*8-3*i)%13,GOLD)
        animate(t,(16,32,32,20),flame,6,190)
        for x in (16,29):
            a.rect(x,53,18,4,'a23c27')
            a.disk(x,55,2,GOLD)
            a.dot(x,55,INK)
    elif k==1:
        a.sky(21,57,'807cca','ffb78e')
        a.disk(39,30,6,WHITE)
        for x in range(0,64,5):a.rect(x,rng.randrange(39,48),5,20,'63477c')
        for x in (0,14,47,61):a.rect(x,21,3,38,INK)
        a.rect(0,35,64,2,INK)
        a.rect(0,57,64,7,'b76962')
        a.rect(0,57,64,1,GOLD)
        a.oval(30,51,9,6,INK)
        a.oval(30,42,8,7,INK)
        for j in range(6):
            for x in (23,36):a.rect(x-j//2,32+j,1+j,1,INK)
        a.rect(25,48,11,2,CORAL)
        a.disk(31,49,1,GOLD)
        def blink(f,i):
            for x in (2,10):
                f.rect(x,1,3,1 if i==5 else 3,GOLD)
                f.dot(x+1,2,INK)
            f.dot(7,4,'ff96a6')
        animate(t,(23,40,15,6),blink,8,520)
        for j in range(12):a.disk(37+j,55-round(j*.05*j),1,INK)
        a.rect(4,51,6,6,CORAL)
        for x in (4,7,10):a.oval(x,48,1,3,'70c386')
    elif k==2:
        a.sky(21,48,'62b2c5','fef8bf')
        a.disk(11,31,6,'fff3a6')
        for x in range(64):
            a.rect(x,round(46+5*sin(x*.12)),1,22,'639866')
            a.rect(x,round(54+4*cos(x*.09)),1,19,'307669')
        for j in range(70):a.dot(rng.randrange(64),rng.randrange(53,64),rng.choice([GOLD,WHITE,CORAL]))
        for j in range(18):a.rect(35-j//5,37+j,11+2*(j//5),1,'ffdea1')
        a.rect(38,48,4,7,'844944')
        for j in range(8):a.rect(40-j,28+j,1+2*j,1,'ac4c38')
        def wind(f,i):
            for j in range(4):
                angle=(i/8+j)*pi/2
                for r in range(2,14):
                    for d in range(-1,2 if r>4 else 0):
                        f.dot(14+r*cos(angle)-d*sin(angle),14+r*sin(angle)+d*cos(angle),WHITE if d>=0 else '925a48')
            f.disk(14,14,2,'764035')
        animate(t,(26,21,29,29),wind,8,220)
    else:
        if k==3:
            a.sky(21,63,'506778','e8a665')
            for x in (1,7,14,48,55,61):
                a.rect(x,21,2,30,'23504a')
                for j in range(24,42,5):a.rect(x-1,j,4,1,'78a367')
            a.oval(32,51,33,14,'715664')
            a.oval(32,50,29,10,'4eaeaa')
            a.oval(32,46,12,9,'bd804c')
            for x in (23,41):a.disk(x,38,3,'8f5537')
            a.oval(32,46,10,8,'e2a65d')
            for x in (25,36):a.rect(x,44,4,1,INK)
            a.oval(32,48,5,3,'ffd58d')
            a.rect(30,46,4,2,INK)
            a.disk(32,36,4,'ff8324')
            a.rect(32,31,4,2,'6cb935')
            for x in (9,51):a.disk(x,51,3,GOLD)
        else:
            a.sky(21,63,'51364c','b4755b')
            for x in (6,19,45,58):a.rect(x,21,1,26,'c98668')
            a.rect(0,49,64,15,'87473e')
            a.oval(29,57,22,4,'eeb57c')
            a.oval(43,47,6,6,'f4ce98')
            a.oval(43,47,3,4,'693b41')
            for j in range(15):a.rect(15+j//4,41+j,27-j//2,1,'ffddaa')
            a.oval(28,41,13,4,WHITE)
            a.oval(28,41,11,3,'582a2d')
            a.rect(20,46,2,6,WHITE)
            a.rect(26,49,7,2,'d47a42')
        def steam(f,i):
            for x in (4,12,21):
                for j in range(8):f.dot(x+2*sin((j+i)*pi/4),j+1,'ffe9c2')
        animate(t,(17,21,27,10),steam,8,310)
    return t

def space(name,k):
    bg=['181338','0b1b37','241940','111d43','361732'][k]
    t=base(name,bg,'e6f6ff')
    rng=Random(235+k)
    a=t.art
    a.sky(21,63,bg,['61298b','365387','952b6d','34858d','c8513f'][k])
    stars(a,rng,65,22,64)
    if k==0:
        for i in range(600):
            r=(i/600)**.6
            angle=r*7+(i%2)*pi
            x=31+round(27*r*cos(angle)+rng.gauss(0,1.3))
            y=42+round(12*r*sin(angle)-(x-31)*.36+rng.gauss(0,1.7))
            if y>20:a.dot(x,y,rng.choice(['a960eb','70daff','6c56de','f7bfff',WHITE]))
        for i,c in enumerate(['c572ca','ffb6bf',WHITE]):a.oval(31,42,7-i*2,4-i,c)
        for x,y in [(11,33),(48,48),(20,60)]:a.star(x,y,'86edff')
        twinkle(t,31,41)
    elif k==1:
        a.disk(39,32,10,'2c64ba')
        a.disk(37,30,8,'4bb9f1')
        for j in range(12):
            a.rect(rng.randrange(32,42),rng.randrange(26,35),rng.randrange(2,6),1,rng.choice([WHITE,'a3eb98']))
        a.oval(27,63,48,16,'c8cce1')
        for x,y,r in [(5,58,7),(18,52,3),(50,55,6),(34,62,8)]:
            a.oval(x,y,r,2,'77789b')
            a.rect(x-r+2,y+1,r+1,1,WHITE)
        a.disk(30,49,8,'889eca')
        a.disk(29,48,6,'fff2da')
        a.rect(21,48,19,5,'576589')
        a.rect(25,49,11,2,'9bfbff')
        a.rect(15,32,1,17,WHITE)
        a.rect(16,32,7,5,CORAL)
        twinkle(t,15,31)
    elif k==2:
        a.disk(31,42,15,'63276a')
        for j in range(-14,15):
            half=int((210-j*j)**.5)
            a.rect(31-half,j+42,2*half,1,['ffad69','ee6680','c64989','fc8b69'][(j//3)%4])
            a.rect(31+half-3,j+42,3,1,'b7446e')
        for x in range(4,60):
            d=x-31
            y=round(43-d*.33+6*(1-(d/28)**2)**.5)
            a.rect(x,y,1,3,'b561b9')
            a.dot(x,y,'ffe4b3')
            a.dot(x,y+4,'e583d0')
            if abs(d)>15:a.dot(x,y-round(12*(1-(d/28)**2)**.5),GOLD)
        a.disk(51,30,3,'7ae6fa')
        twinkle(t,10,29)
    elif k==3:
        def aurora(f,i):
            for x in range(64):
                y=round(11+3*sin(x*.2+i*pi/4)+2*cos(x*.1))
                for j in range(10):
                    f.dot(x,y-j,blend('52edbf','14284a',j/10))
                f.dot(x,y+1,'92defe')
        animate(t,(0,21,64,18),aurora,8,490)
        peaks(a,[(0,47),(14,39),(22,48),(35,40),(53,50),(63,41),(64,43)],'454578','272657','c5d9ec')
        for x in range(0,64,3):a.pine(x,61,rng.randrange(4,14),'151934')
        a.sky(58,63,'7098ad','43587f')
        for j in range(11):
            a.rect(32-j,49+j,2*j+1,1,'f58c48')
            a.rect(32-j,49+j,j,1,'ffd275')
        a.rect(32,54,2,6,INK)
    else:
        a.disk(12,31,5,'ffd8b1')
        peaks(a,[(0,37),(8,46),(33,39),(51,46),(60,33),(64,38)],'cb5b42','9a3342')
        a.sky(49,63,'ef8751','a03934')
        for _ in range(32):a.rect(rng.randrange(64),rng.randrange(51,64),rng.randrange(1,5),1,'742f3c')
        a.rect(28,39,5,7,INK)
        a.rect(23,36,10,5,WHITE)
        a.rect(24,37,3,3,INK)
        a.rect(29,37,3,3,INK)
        a.rect(21,45,23,7,'f6be75')
        a.rect(17,44,30,2,WHITE)
        for x in (21,32,43):
            a.disk(x,53,4,INK)
            a.disk(x,53,2,'7b5b66')
        a.rect(39,32,1,14,WHITE)
        def beacon(f,i):f.disk(2,2,1+[0,1,0,0][i],WHITE if i==1 else CORAL)
        animate(t,(37,30,5,5),beacon,4,410)
    return t


def game(name,k):
    bg=['252659','183e37','1f123c','251541','0a2d50'][k]
    t=base(name,bg,'caf08f' if k==1 else WHITE)
    a=t.art
    rng=Random(56)
    if k==0:
        a.sky(20,63,'426aca','97edde')
        for x,y in ((3,30),(26,26),(50,36)):
            a.disk(x+4,y,3,WHITE)
            a.rect(x,y,12,3,WHITE)
        for x,y in ((0,52),(25,47),(48,40)):
            a.rect(x,y,17,19,'854856')
            a.rect(x,y,17,3,'bbf755')
            a.rect(x,y+3,17,2,'37954c')
            for j in range(14):a.rect(x+rng.randrange(16),y+5+rng.randrange(12),2,1,'f4955e')
        a.rect(6,44,8,8,INK)
        a.rect(5,43,10,5,'f75e38')
        a.rect(8,45,6,2,WHITE)
        a.rect(12,45,1,2,INK)
        a.rect(6,51,3,1,GOLD)
        a.rect(12,51,3,1,GOLD)
        a.rect(55,25,1,15,INK)
        a.rect(56,25,7,5,CORAL)
        def coin(f,i):
            w=[3,2,1,0,1,2][i]
            f.oval(4,5,w+1,5,'d15d24')
            f.oval(4,5,w,4,'ffe34e')
            f.rect(4,2,1,4,WHITE)
        animate(t,(29,31,9,11),coin,6,170)
    elif k==1:
        a.border(2,2,60,60,'96be66')
        a.rect(4,22,56,37,'b8d677')
        for x in range(5,59,3):a.dot(x,55,bg)
        for x in (14,50):
            a.rect(x,40,1,14,bg)
            a.disk(x,40,4,'588654')
            a.disk(x,40,2,bg)
            a.rect(x-3,46,3,2,bg)
        a.oval(32,47,10,7,bg)
        a.oval(32,46,8,6,'80ab59')
        for x in (28,35):a.rect(x,44,2,4,bg)
        a.rect(30,49,4,1,bg)
        a.rect(32,34,1,7,bg)
        def sprout(f,i):
            for x in (6,14):
                f.oval(x,6+round(2*sin(i*pi/3)),4,2,bg)
                f.rect(x,6+round(2*sin(i*pi/3)),3,1,'609356')
        animate(t,(22,24,21,12),sprout)
    elif k==2:
        for j in range(5):
            a.border(2+j*2,21+j*2,60-j*4,41-j*4,['6241c4','ff61c6','291548','40ccea','211139'][j])
        for x in range(14,51,7):
            for y,c in [(33,'ef538a'),(37,GOLD),(41,'5cdbc1')]:a.rect(x,y,6,3,c)
        def pong(f,i):
            offset=[0,4,8,12,16,12,8,4][i]
            f.rect(6+offset,10,12,2,'59cfee')
            f.disk(10+offset,8-abs(4-i)*2,1,WHITE)
        animate(t,(12,45,40,12),pong,8,160)
    elif k==3:
        a.sky(21,42,'7d328f','ff625e')
        a.disk(32,34,11,GOLD)
        for y in range(30,45,3):a.rect(21,y,23,1,'eb5374')
        for x in range(0,64,4):
            if x<20 or x>44:
                a.rect(x,rng.randrange(27,40),4,20,INK)
                a.rect(x,37,2,1,'8dfaea')
        a.rect(0,43,64,21,'41206b')
        for y in range(44,64,4):a.rect(0,y,64,1,'bf4489')
        for j in range(20):
            a.rect(29-j,44+j,7+2*j,1,INK)
            a.dot(28-j,44+j,'ff72c0')
            a.dot(36+j,44+j,'ff72c0')
        def road(f,i):
            for j in range(9):
                if (i+j)%5<2:f.rect(2,j,1,1,WHITE)
        animate(t,(30,44,5,9),road,5,130)
        a.rect(21,56,22,6,CORAL)
        a.rect(24,53,16,4,'db3254')
        a.rect(25,54,14,2,INK)
        for x in (22,37):a.rect(x,57,5,2,WHITE)
        a.rect(28,60,8,2,INK)
    else:
        a.sky(21,63,'136291','102143')
        for x in range(64):
            a.rect(x,rng.randrange(56,61),1,9,'e59858')
        for x in (4,11,54,60):
            for j in range(17):a.rect(round(x+sin(j*.6)*2),59-j,2,1,'1eae9e')
        a.rect(21,45,24,13,'824037')
        for x in (21,30,42):a.rect(x,45,3,13,GOLD)
        a.rect(21,48,24,2,GOLD)
        a.rect(31,49,1,3,INK)
        for j in range(12):a.disk(23+rng.randrange(20),43+rng.randrange(3),1,'fff080')
        def fish(f,i):
            x=[4,6,9,12,14,12,9,6][i]
            for j in range(4):f.rect(x-7+j,1+j,1,8-j*2,GOLD)
            f.oval(x,5,5,3,CORAL)
            f.dot(x+3,4,INK)
            f.rect(x-1,2,2,7,WHITE)
        animate(t,(7,25,23,12),fish,8,330)
        twinkle(t,40,41)
    return t

def minimal(name,k):
    bg=['142638','eee1c5','f7e8c4','102b32'][k]
    fg=['ffe098','27252c','122a49','bcfccc'][k]
    t=base(name,bg,fg,38)
    a=t.art
    if k==0:
        for j in range(60):
            ang=j*pi/30
            for r in range(29 if j%5 else 26,31):
                a.dot(31+cos(ang)*r,31+sin(ang)*r,fg if j%5==0 else '496376')
        def arc(f,i):
            f.line(11,0,11,7,fg)
            f.line(11,7,11+i,7,'96603e')
            f.disk(4+i*2,2,2,CORAL)
        animate(t,(20,11,23,9),arc,8,500)
        a.rect(29,47,6,1,fg)
    elif k==1:
        for x in (6,35):
            a.rect(x-1,19,25,26,'b6a98f')
            a.rect(x-1,18,25,26,bg)
            a.border(x-1,18,25,26,fg)
        for x in (4,29,33,58):a.rect(x,29,2,4,fg)
        a.rect(6,12,51,1,fg)
        a.rect(6,50,51,1,fg)
        def tick(f,i):
            for j in range(8):f.rect(6*j,0,4,2,CORAL if i==j else '948976')
        animate(t,(9,54,47,2),tick,8,500)
    elif k==2:
        a.disk(13,11,9,'e04530')
        a.rect(26,2,14,18,'174d9b')
        for j in range(18):a.rect(51-j//2,2+j,1+2*(j//2),1,'ffab15')
        a.rect(5,44,54,3,fg)
        a.rect(5,49,26,12,'efab26')
        a.rect(33,49,26,12,'d74b36')
        def roll(f,i):
            f.disk(6+[0,4,8,12,14,12,8,4][i],5,5,fg)
        animate(t,(32,49,28,12),roll,8,240)
    else:
        for j in range(5):
            a.line(9+j*5,20,19+j*5,10,'40bda1')
            a.line(19+j*5,10,29+j*5,20,'40bda1')
        a.disk(51,10,5,GOLD)
        def waves(f,i):
            for j,color in enumerate(['67dfcf','35b4a5','2a828c']):
                for x in range(62):f.dot(x,4+j*4+2*sin(x*pi/12+i*pi/4),color)
        animate(t,(1,45,62,17),waves,8,360)
    return t


def collection():
    for (group,names),draw in zip(GROUPS.items(),(valley,city,home,space,game,minimal)):
        for k,name in enumerate(names.split()):
            definition=draw(name,k).definition()
            definition['series']=group
            slug=hashlib.sha256(('mini-time/studio/'+name).encode()).hexdigest()[:24]
            yield 'user-'+slug,definition


def encode(theme):
    data=json.dumps(theme,ensure_ascii=False,separators=(',',':')).encode()
    if len(data)>MAX_THEME_BYTES:
        raise ValueError(theme['name'])
    for tile in theme['setup'][:-1]:
        _png_dimensions(tile['image'])
    for frames in theme['sprites']:
        for tile in frames:
            _png_dimensions(tile['image'])
    return data


def build(folder):
    folder.mkdir(exist_ok=True,parents=True)
    for key,theme in collection():
        data=encode(theme)
        dest=folder/(key+'.json')
        if dest.exists() and dest.read_bytes()!=data:
            raise FileExistsError('Use a fresh output directory: '+str(dest))
        dest.write_bytes(data)
        print(key,theme['name'],len(data))


def web_bundle():
    return 'const SERIES='+json.dumps(dict(collection()),ensure_ascii=False,separators=(',',':'))+';\n'


def offline(folder):
    web=Path(__file__).resolve().parents[1]/'theme-maker'
    html=(web/'gallery.html').read_text(encoding='utf8')
    html=html.replace('<header id="site"></header><script src="/site.js"></script>', '').replace('<link rel="stylesheet" href="/mini.css">',
          '<style>'+(web/'mini.css').read_text(encoding='utf8')+'</style>')
    for script in ['font','big-font','series','faces','gallery']:
        body=web_bundle() if script=='series' else (web/(script+'.js')).read_text(encoding='utf8')
        html=html.replace(f'<script src="/{script}.js"></script>', '<script>'+body+'</script>')
    (folder/'gallery.html').write_text(html,encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--web',action='store_true',help='Regenerate the public example collection')
    args=parser.parse_args()
    build(args.output)
    offline(args.output)
    if args.web:
        target=Path(__file__).resolve().parents[1]/'theme-maker'/'series.js'
        target.write_bytes(web_bundle().encode())
