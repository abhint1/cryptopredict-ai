import argparse, asyncio, time
from app.binance import BinanceClient, backfill_symbol

async def main():
    p = argparse.ArgumentParser(description="Backfill Binance USD-M Futures candles")
    p.add_argument("symbol", help="e.g. BTCUSDT")
    p.add_argument("--interval", choices=["5m","15m"], default="5m")
    p.add_argument("--days", type=int, default=30)
    args = p.parse_args()
    if args.days < 1:
        p.error("--days must be at least 1")
    client = BinanceClient()
    try:
        start = int((time.time() - args.days * 86400) * 1000)
        n = await backfill_symbol(client,args.symbol.upper(),args.interval,start)
        print(f"Saved {n:,} {args.interval} candles for {args.symbol.upper()}")
    finally:
        await client.close()

if __name__ == "__main__": asyncio.run(main())
