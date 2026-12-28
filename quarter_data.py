"""Three calendar months of public USD-M perpetual candles. All times are UTC."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import math
import time
from urllib.parse import urlencode
from urllib.request import urlopen
from engine import choose, scan
from market import DATA, MARKETS, COINS, STEP
from replays import stamp

START = stamp(2026,9,28,0)
END = stamp(2026,12,28,0)
CACHE = DATA/"quarter.json.gz"


def fetch(route, **params):
    if route not in ("klines", "fundingRate"):
        raise ValueError("Only public history is allowed")
    url="https://fapi.binance.com/fapi/v1/"+route+"?"+urlencode(params)
    for attempt in range(4):
        try:
            with urlopen(url,timeout=20) as res:
                return json.load(res)
        except (OSError,ValueError):
            if attempt==3:
                raise
            time.sleep(2**attempt)


def series(coin, start, end):
    price, rates = {}, {}
    cur=start
    symbol=coin+"USDT"
    while cur < end:
        page=fetch("klines",symbol=symbol,interval="5m",startTime=cur*1000,
                   endTime=end*1000-1,limit=1000)
        if not page:
            raise ValueError(f"Missing {coin} history at {cur}")
        for rec in page:
            o,h,l,c,v=map(float,rec[1:6])
            if (rec[0]!=cur*1000 or rec[6]!=(cur+STEP)*1000-1 or
                not 0<l<=min(o,c)<=max(o,c)<=h or v<0 or
                not all(map(math.isfinite,(o,h,l,c,v)))):
                raise ValueError(f"Invalid {coin} candle at {cur}")
            price[cur]=[o,h,l,c,v]
            cur+=STEP
        time.sleep(.12)
    if coin in COINS:
        fund=fetch("fundingRate",symbol=symbol,startTime=start*1000,endTime=end*1000-1,limit=1000)
        for row in fund:
            t=int(row["fundingTime"])//3600000*3600
            rate=float(row["fundingRate"])
            if t in rates or not math.isfinite(rate) or row["symbol"]!=symbol:
                raise ValueError("Unexpected funding record")
            rates[t]=rate
        dates=[start]+sorted(rates)+[end]
        if any(b-a>8*3600 for a,b in zip(dates,dates[1:])):
            raise ValueError("Funding gap in "+coin)
    return price,rates


def data():
    if CACHE.exists():
        rows=json.loads(gzip.decompress(CACHE.read_bytes()))
    else:
        start=START-6*STEP
        with ThreadPoolExecutor(3) as pool:
            jobs={s:pool.submit(series,s,start,END) for s in MARKETS}
        seq={s:f.result() for s,f in jobs.items()}
        rows=[{"t":t,"bars":{s:seq[s][0][t] for s in MARKETS},
               "rates":{s:seq[s][1].get(t,0.) for s in COINS} if t%3600==0 else {}}
              for t in range(start,END,STEP)]
        DATA.mkdir(exist_ok=True)
        buf=CACHE.with_suffix(".tmp")
        buf.write_bytes(gzip.compress(json.dumps(rows,separators=(",",":")).encode(),mtime=0))
        buf.replace(CACHE)
    if (len(rows)!=(END-START)//STEP+6 or
            any(r["t"]!=START+(i-6)*STEP for i,r in enumerate(rows))):
        raise ValueError("Incorrect history window")
    return rows


if __name__=="__main__":
    rows=data()
    eligible=[p for i in range(6,len(rows)) if (p:=choose(scan(rows[i-6:i+1])))]
    print(len(rows)-6,"candles per asset",len(eligible),"raw signals")
