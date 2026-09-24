import asyncio
from src.main import main
from src.exchange.mexc_client import MEXCClient
from src.scanner.universe import UniverseScanner
from src.logger import logger

async def main():
    logger.info("="*50)
    logger.info("Starting MEXC SPOT Signal Scanner (Phase 1 Test)")
    logger.info("="*50)
    
    client = MEXCClient()
    scanner = UniverseScanner(client)
    
    try:
        universe = await scanner.get_universe()
        
        if not universe:
            logger.warning("[SCAN] No eligible symbols found.")
            return

        # Test fetching klines for the top 3 symbols to verify Data Layer
        test_symbols = universe[:3]
        for symbol in test_symbols:
            logger.info(f"[TEST] Fetching 1h klines for {symbol}...")
            klines = await client.get_klines(symbol, "1h", limit=10)
            if klines:
                logger.info(f"[TEST] Success: Received {len(klines)} candles for {symbol}. Last close: {klines[-1].close}")
            else:
                logger.warning(f"[TEST] Warning: No klines returned for {symbol}")
            
    except Exception as e:
        logger.error(f"[ERROR] Fatal error during scan: {e}", exc_info=True)
    finally:
        await client.close()
        logger.info("Scanner finished execution.")

if __name__ == "__main__":
    asyncio.run(main())
