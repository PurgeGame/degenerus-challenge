from itertools import product
BASE={3:.5,4:3,5:10,6:100,7:625,8:18173.28,9:230000}; ADD={6:2.4,7:46,8:1050,9:224084.32}
def dist():
    lane=[]   # non hero: (points, wild, prob)
    for sym in (0,1):
        ps=1/8 if sym else 7/8
        lane+= [(sym+1,1,ps/16),(sym+1,0,ps*15/16/8),(sym,0,ps*15/16*7/8)]
    hero=[(s+1+w,w,(1/8 if s else 7/8)*(1/16 if w else 15/16)) for s in (0,1) for w in (0,1)]
    d={}
    for a in product(hero,lane,lane,lane):
        S=sum(x[0] for x in a);W=sum(x[1] for x in a);p=1
        for x in a:p*=x[2]
        d[S,W]=d.get((S,W),0)+p
    return d
D=dist()
def roi(a): a*=100; return .90+a*(.0891)/305 if a<=305 else .9891+(a-305)*.0079/195 if a<=500 else .997
def parts(S,W,r):                    # per 1 staked: (ETH, box) before the futurepool cap
    if S<3: return 0,0
    pay=(BASE[S]*r+ADD.get(S,0))*(1+W/4)
    if pay<=3: return pay,0
    e=max(2.5,pay/4); return e,pay-e
if __name__=='__main__':
    print(sum(D.values()))
    for a in (0,.6,1.5,3.05,4):
        r=roi(a);E=sum(p*parts(S,W,r)[0] for (S,W),p in D.items());B=sum(p*parts(S,W,r)[1] for (S,W),p in D.items());print(a,r,'eth',E,'box',B,'tot',E+B,'break-even box value',(1-E)/B)
    for S in range(3,10):
        p=sum(q for (s,W),q in D.items() if s==S);b=sum(q*parts(S,W,.9891)[1] for (s,W),q in D.items() if s==S);e=sum(q*parts(S,W,.9891)[0] for (s,W),q in D.items() if s==S);print(S,'1 in',round(1/p),'eth',round(e,4),'box rtp',round(b,4),'avg box',round(b/p,1))
