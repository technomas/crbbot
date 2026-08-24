"""
==============================================================================
Crypto Signal Bot - Signal Pipeline
==============================================================================
خط الإنتاج الرئيسي الذي يجمع كل المكونات:
1. MarketDataManager: جلب البيانات
2. TechnicalIndicators: حساب المؤشرات
3. MarketStructureAnalyzer: تحليل الهيكل
4. PatternDetector: اكتشاف الأنماط
5. MultiTimeframeAnalyzer: تحليل MTF
6. ScoringEngine: تقييم الإشارة

الاستخدام:
    pipeline = SignalPipeline()
    result = pipeline.analyze_symbol("BTCUSDT")
    # => SignalResult كامل
==============================================================================
"""

from typing import Dict, List, Optional, Any
from datetime import datetime, timezone
import logging

from data.market_data import MarketDataManager
from strategy.scoring import ScoringEngine, MarketData, SignalResult
from strategy.mtf import MultiTimeframeAnalyzer, analyze_multi_timeframe
from indicators.technical import TechnicalIndicators
from indicators.market_structure import MarketStructureAnalyzer
from indicators.patterns import PatternDetector
from data.candle_utils import sanitize_klines

logger = logging.getLogger(__name__)


class SignalPipeline:
    """
    خط الإنتاج الرئيسي للإشارات
    
    يجمع البيانات من جميع المصادر ويعالجها لتوليد إشارة كاملة.
    """
    
    # الأطر الزمنية المستخدمة
    TIMEFRAMES = ["15m", "1h", "4h", "1d", "1W"]
    
    def __init__(
        self,
        market_data_manager: Optional[MarketDataManager] = None,
        scoring_engine: Optional[ScoringEngine] = None,
    ):
        self.market_data = market_data_manager or MarketDataManager()
        self.scoring_engine = scoring_engine or ScoringEngine()
        
        # المكونات الفرعية
        self.indicators = TechnicalIndicators()
        self.structure_analyzer = MarketStructureAnalyzer()
        self.pattern_detector = PatternDetector()
        # Unified MTF engine: one source of truth.\n        self.mtf_analyzer = MultiTimeframeAnalyzer()
        
        logger.info("🚀 SignalPipeline initialized")
    
    def analyze_symbol(self, symbol: str) -> SignalResult:
        """
        التحليل الكامل لعملة واحدة
        
        Args:
            symbol: رمز العملة (مثل "BTCUSDT")
        
        Returns:
            SignalResult كامل مع كل التفاصيل
        """
        logger.info(f"🔍 Starting full analysis for {symbol}")
        
        try:
            # ── 1. جلب البيانات الخام ──
            raw_data = self.market_data.get_full_market_data(symbol)
            
            if not raw_data["success"]:
                logger.error(f"❌ Failed to fetch data for {symbol}: {raw_data['errors']}")
                return self._create_error_result(symbol, "Data fetch failed")
            
            # ── 2. إزالة الشمعة غير المكتملة قبل أي مؤشر ──
            # هذا يمنع Lookahead Bias في live scans.
            raw_data["klines"] = sanitize_klines(raw_data["klines"])

            # ── 3. حساب المؤشرات لكل إطار ──
            indicators_by_tf = self.indicators.calculate_for_all_timeframes(
                raw_data["klines"]
            )
            
            # ── 4. تحليل الهيكل لكل إطار ──
            structure_by_tf = {}
            patterns_by_tf = {}
            
            for tf, klines in raw_data["klines"].items():
                if not klines:
                    continue
                
                try:
                    df = self.indicators.klines_to_dataframe(klines)
                    if len(df) < 50:
                        continue
                    
                    # حساب المؤشرات على df (مطلوب للـ divergence)
                    self.indicators.calculate_all(df)
                    
                    # تحليل الهيكل
                    structure = self.structure_analyzer.analyze(df)
                    structure_by_tf[tf] = structure
                    
                    # اكتشاف الأنماط (على 1H و 15M فقط)
                    if tf in ["1h", "15m"]:
                        patterns = self.pattern_detector.detect_all(
                            df,
                            structure["swing_highs"],
                            structure["swing_lows"],
                        )
                        patterns_by_tf[tf] = patterns
                
                except Exception as e:
                    logger.warning(f"⚠️ Error analyzing {tf}: {e}")
                    continue
            
            # ── 5. Unified MTF analysis ──
            # The MTF engine consumes only sanitized/closed candles and is
            # executed once. Scoring must consume this result instead of
            # recalculating MTF independently.
            mtf_result = analyze_multi_timeframe(raw_data["klines"])

            # ── 6. بناء MarketData object ──
            market_data = self._build_market_data(
                symbol=symbol,
                raw_data=raw_data,
                indicators_by_tf=indicators_by_tf,
                structure_by_tf=structure_by_tf,
                patterns_by_tf=patterns_by_tf,
            )
            
            # ── 6. تشغيل Scoring Engine ──
            result = self.scoring_engine.evaluate_signal(market_data)
            
            logger.info(
                f"✅ Analysis complete for {symbol}: "
                f"Score={result.total_score}/100, "
                f"Decision={result.decision.value}"
            )
            
            return result
        
        except Exception as e:
            logger.error(f"❌ Error analyzing {symbol}: {e}")
            import traceback
            traceback.print_exc()
            return self._create_error_result(symbol, str(e))
    
    def _build_market_data(
        self,
        symbol: str,
        raw_data: Dict,
        indicators_by_tf: Dict,
        structure_by_tf: Dict,
        patterns_by_tf: Dict,
    ) -> MarketData:
        """بناء MarketData object من البيانات المجمعة"""
        
        ticker = raw_data.get("ticker", {}) or {}
        btc_data = raw_data.get("btc", {}) or {}
        
        # استخراج البيانات من الإطار الأساسي (1H)
        ind_1h = indicators_by_tf.get("1h", {})
        ind_4h = indicators_by_tf.get("4h", {})
        ind_1d = indicators_by_tf.get("1d", {})
        ind_1w = indicators_by_tf.get("1W", {})
        
        struct_1h = structure_by_tf.get("1h", {})
        struct_15m = structure_by_tf.get("15m", {})
        struct_4h = structure_by_tf.get("4h", {})
        
        patterns_1h = patterns_by_tf.get("1h", {})
        patterns_15m = patterns_by_tf.get("15m", {})
        
        # بناء dicts للمؤشرات متعددة الأطر
        rsi_dict = {tf: ind.get("rsi") for tf, ind in indicators_by_tf.items() if ind.get("rsi")}
        ema_fast_dict = {tf: ind.get("ema_fast") for tf, ind in indicators_by_tf.items() if ind.get("ema_fast")}
        ema_slow_dict = {tf: ind.get("ema_slow") for tf, ind in indicators_by_tf.items() if ind.get("ema_slow")}
        atr_dict = {tf: ind.get("atr") for tf, ind in indicators_by_tf.items() if ind.get("atr")}
        macd_dict = {tf: ind.get("macd") for tf, ind in indicators_by_tf.items() if ind.get("macd")}
        macd_sig_dict = {tf: ind.get("macd_signal") for tf, ind in indicators_by_tf.items() if ind.get("macd_signal")}
        vol_ma_dict = {tf: ind.get("volume_ma") for tf, ind in indicators_by_tf.items() if ind.get("volume_ma")}
        curr_vol_dict = {tf: ind.get("current_volume") for tf, ind in indicators_by_tf.items() if ind.get("current_volume")}
        obv_dict = {tf: ind.get("obv") for tf, ind in indicators_by_tf.items() if ind.get("obv")}
        
        # Swing Points
        swing_highs_dict = {tf: s.get("swing_highs", []) for tf, s in structure_by_tf.items()}
        swing_lows_dict = {tf: s.get("swing_lows", []) for tf, s in structure_by_tf.items()}
        
        # Support/Resistance من 1H
        support_levels = struct_1h.get("support_levels", [])
        resistance_levels = struct_1h.get("resistance_levels", [])
        
        # Bullish Divergence (من 1H)
        has_bullish_div = patterns_1h.get("has_bullish_divergence", False)
        
        # استخراج 24h data
        current_price = float(ticker.get("lastPrice", 0))
        open_24h = float(ticker.get("openPrice", current_price))
        high_24h = float(ticker.get("highPrice", current_price))
        low_24h = float(ticker.get("lowPrice", current_price))
        volume_24h = float(ticker.get("volume", 0))
        quote_volume_24h = float(ticker.get("quoteVolume", 0))
        
        # BTC data
        btc_price = btc_data.get("price")
        btc_change_24h = btc_data.get("change_24h")
        btc_change_4h = btc_data.get("change_4h")
        btc_dominance = btc_data.get("dominance")
        
        # حساب EMA لـ BTC من klines الخاصة به
        btc_ema_fast = {}
        btc_ema_slow = {}
        btc_klines = btc_data.get("klines", {})
        for tf, klines in btc_klines.items():
            if klines:
                try:
                    df = self.indicators.klines_to_dataframe(klines)
                    if len(df) >= 50:
                        btc_ind = self.indicators.calculate_all(df)
                        if btc_ind.get("ema_fast"):
                            btc_ema_fast[tf] = btc_ind["ema_fast"]
                        if btc_ind.get("ema_slow"):
                            btc_ema_slow[tf] = btc_ind["ema_slow"]
                except Exception:
                    pass
        
        # بناء MarketData
        market_data = MarketData(
            symbol=symbol,
            current_price=current_price,
            open_24h=open_24h,
            high_24h=high_24h,
            low_24h=low_24h,
            volume_24h=volume_24h,
            quote_volume_24h=quote_volume_24h,
            
            ohlcv=raw_data["klines"],
            
            # المؤشرات
            rsi=rsi_dict,
            ema_fast=ema_fast_dict,
            ema_slow=ema_slow_dict,
            atr=atr_dict,
            macd=macd_dict,
            macd_signal=macd_sig_dict,
            
            # الحجم
            volume_ma=vol_ma_dict,
            current_volume=curr_vol_dict,
            obv=obv_dict,
            
            # Derivatives — map the exact field consumed by ScoringEngine.
            open_interest=raw_data.get("open_interest"),
            open_interest_change_24h=raw_data.get("open_interest_change_24h"),
            funding_rate=raw_data.get("funding_rate"),
            liquidations_24h=raw_data.get("liquidations_24h"),
            
            # BTC data
            btc_price=btc_price,
            btc_change_24h=btc_change_24h,
            btc_change_4h=btc_change_4h,
            btc_dominance=btc_dominance,
            fear_greed_index=raw_data.get("fear_greed"),
            
            # Spread
            bid_ask_spread=raw_data.get("spread"),
            
            # Swing Points
            swing_highs=swing_highs_dict,
            swing_lows=swing_lows_dict,
            
            # S/R
            support_levels=support_levels,
            resistance_levels=resistance_levels,
            
            # Divergence
            has_bullish_divergence=has_bullish_div,
        )

        # Data quality is explicit and inspectable by later scoring stages.
        available_tfs = [tf for tf, candles in raw_data["klines"].items() if candles]
        market_data.extra["data_quality"] = {
            "available_timeframes": available_tfs,
            "required_timeframes": list(self.TIMEFRAMES),
            "timeframe_coverage": len(available_tfs) / len(self.TIMEFRAMES),
            "derivatives_available": any(
                raw_data.get(k) is not None
                for k in ("open_interest_change_24h", "funding_rate")
            ),
            "optional_sources": {
                "fear_greed": raw_data.get("fear_greed") is not None,
                "btc_dominance": btc_data.get("dominance") is not None,
                "spread": raw_data.get("spread") is not None,
            },
        }
        
        # إضافة BTC EMAs
        market_data.extra["btc_ema_fast"] = btc_ema_fast
        market_data.extra["btc_ema_slow"] = btc_ema_slow
        
        return market_data
    
    def _create_error_result(self, symbol: str, error_msg: str) -> SignalResult:
        """إنشاء SignalResult في حالة الفشل"""
        from strategy.scoring import SignalDecision
        
        return SignalResult(
            symbol=symbol,
            current_price=0.0,
            timestamp=datetime.now(timezone.utc),
            total_score=0.0,
            decision=SignalDecision.NO_TRADE,
            reasons=[f"❌ Error: {error_msg}"],
            mandatory_checks_passed=False,
            failed_mandatory_checks=["ERROR"],
        )
    
    def close(self) -> None:
        """إغلاق جميع الموارد"""
        self.market_data.close()
        logger.info("🔌 SignalPipeline closed")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s"
    )
    
    print("=" * 70)
    print("🚀 Signal Pipeline - Integration Test")
    print("=" * 70)
    
    pipeline = SignalPipeline()
    
    try:
        # Test: BTC
        print("\n📊 Analyzing BTC/USDT...")
        result = pipeline.analyze_symbol("BTCUSDT")
        
        print(f"\n{'='*70}")
        print(f"🎯 Signal Result for {result.symbol}")
        print(f"{'='*70}")
        print(f"Total Score: {result.total_score}/100")
        print(f"Decision: {result.decision.value}")
        print(f"Market Regime: {result.market_regime.value if result.market_regime else 'N/A'}")
        print(f"\nTrade Levels:")
        print(f"  Entry: ${result.entry_price or 0:.2f}")
        print(f"  Stop Loss: ${result.stop_loss or 0:.2f}")
        print(f"  TP1: ${result.take_profit_1 or 0:.2f} (R:R = {result.risk_reward_tp1 or 0:.2f})")
        print(f"  TP2: ${result.take_profit_2 or 0:.2f} (R:R = {result.risk_reward_tp2 or 0:.2f})")
        print(f"\nScore Breakdown:")
        for key, value in result.score_breakdown.items():
            if value > 0:
                print(f"  • {key}: {value}")
        print(f"\nCategory Scores:")
        for cat, score in result.score_by_category.items():
            print(f"  • {cat}: {score:.2f}")
        print(f"\nMandatory Checks: {'✅ PASSED' if result.mandatory_checks_passed else '❌ FAILED'}")
        if result.failed_mandatory_checks:
            print(f"  Failed: {result.failed_mandatory_checks}")
        
        # Test: ETH
        print(f"\n{'='*70}")
        print(f"📊 Analyzing ETH/USDT...")
        result_eth = pipeline.analyze_symbol("ETHUSDT")
        print(f"\nETH Score: {result_eth.total_score}/100")
        print(f"ETH Decision: {result_eth.decision.value}")
        
        print(f"\n{'='*70}")
        print(f"✅ All pipeline tests completed!")
        print(f"{'='*70}")
    
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        pipeline.close()
