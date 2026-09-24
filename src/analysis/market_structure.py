from typing import List, Tuple
from src.models import Candle, SwingPoint, SwingType, StructureEvent, StructureEventType, MarketStructureResult, MarketTrend
from src.logger import logger

class MarketStructureEngine:
    def __init__(self, left_bars: int = 2, right_bars: int = 2):
        self.left_bars = left_bars
        self.right_bars = right_bars

    def find_swing_points(self, candles: List[Candle]) -> Tuple[List[SwingPoint], List[SwingPoint]]:
        """
        Discovers Swing Highs and Lows.
        CRITICAL: To avoid Look-Ahead Bias, we only confirm a swing at index `i` 
        if we have `right_bars` closed candles after it.
        """
        swing_highs = []
        swing_lows = []
        
        # We can only analyze up to len(candles) - 1 - right_bars 
        # because we need right_bars to confirm the swing.
        # Assuming the last candle in the list is NOT closed yet (current candle),
        # the last CLOSED candle is at len(candles) - 2.
        # So the latest confirmable swing is at: len(candles) - 2 - right_bars.
        
        max_idx = len(candles) - 1 - self.right_bars
        if max_idx < self.left_bars:
            return swing_highs, swing_lows

        for i in range(self.left_bars, max_idx + 1):
            is_high = True
            is_low = True
            
            # Check left bars
            for j in range(1, self.left_bars + 1):
                if candles[i].high <= candles[i-j].high: is_high = False
                if candles[i].low >= candles[i-j].low: is_low = False
            
            # Check right bars
            for j in range(1, self.right_bars + 1):
                if candles[i].high <= candles[i+j].high: is_high = False
                if candles[i].low >= candles[i+j].low: is_low = False

            if is_high:
                swing_highs.append(SwingPoint(
                    type=SwingType.HIGH, price=candles[i].high, index=i, timestamp=candles[i].timestamp
                ))
            if is_low:
                swing_lows.append(SwingPoint(
                    type=SwingType.LOW, price=candles[i].low, index=i, timestamp=candles[i].timestamp
                ))

        return swing_highs, swing_lows

    def analyze(self, candles: List[Candle]) -> MarketStructureResult:
        logger.debug("[STRUCTURE] Analyzing market structure...")
        highs, lows = self.find_swing_points(candles)
        events = self._detect_events(highs, lows)
        trend = self._determine_trend(events)
        
        result = MarketStructureResult(
            trend=trend,
            swing_highs=highs,
            swing_lows=lows,
            events=events
        )
        
        # Populate last HH, HL, LH, LL
        for event in reversed(events):
            if event.type == StructureEventType.HH and not result.last_hh:
                result.last_hh = next((h for h in reversed(highs) if h.index == event.index), None)
            elif event.type == StructureEventType.HL and not result.last_hl:
                result.last_hl = next((l for l in reversed(lows) if l.index == event.index), None)
            elif event.type == StructureEventType.LH and not result.last_lh:
                result.last_lh = next((h for h in reversed(highs) if h.index == event.index), None)
            elif event.type == StructureEventType.LL and not result.last_ll:
                result.last_ll = next((l for l in reversed(lows) if l.index == event.index), None)

        return result

    def _detect_events(self, highs: List[SwingPoint], lows: List[SwingPoint]) -> List[StructureEvent]:
        events = []
        current_trend = MarketTrend.UNKNOWN
        
        # Analyze Lows
        for i in range(1, len(lows)):
            prev, curr = lows[i-1], lows[i]
            if curr.price < prev.price:
                events.append(StructureEvent(type=StructureEventType.LL, price=curr.price, index=curr.index, timestamp=curr.timestamp))
                if current_trend == MarketTrend.BULLISH:
                    # Break of structure to the downside -> CHoCH
                    events.append(StructureEvent(type=StructureEventType.CHoCH, price=curr.price, index=curr.index, timestamp=curr.timestamp, broken_swing_index=prev.index))
                    current_trend = MarketTrend.BEARISH
                else:
                    current_trend = MarketTrend.BEARISH
            else:
                events.append(StructureEvent(type=StructureEventType.HL, price=curr.price, index=curr.index, timestamp=curr.timestamp))
                if current_trend == MarketTrend.BEARISH:
                    # First HL in downtrend -> CHoCH
                    events.append(StructureEvent(type=StructureEventType.CHoCH, price=curr.price, index=curr.index, timestamp=curr.timestamp, broken_swing_index=prev.index))
                    current_trend = MarketTrend.BULLISH
                else:
                    current_trend = MarketTrend.BULLISH

        # Analyze Highs
        for i in range(1, len(highs)):
            prev, curr = highs[i-1], highs[i]
            if curr.price > prev.price:
                events.append(StructureEvent(type=StructureEventType.HH, price=curr.price, index=curr.index, timestamp=curr.timestamp))
                if current_trend == MarketTrend.BEARISH:
                    events.append(StructureEvent(type=StructureEventType.CHoCH, price=curr.price, index=curr.index, timestamp=curr.timestamp, broken_swing_index=prev.index))
                    current_trend = MarketTrend.BULLISH
                else:
                    current_trend = MarketTrend.BULLISH
            else:
                events.append(StructureEvent(type=StructureEventType.LH, price=curr.price, index=curr.index, timestamp=curr.timestamp))
                if current_trend == MarketTrend.BULLISH:
                    events.append(StructureEvent(type=StructureEventType.CHoCH, price=curr.price, index=curr.index, timestamp=curr.timestamp, broken_swing_index=prev.index))
                    current_trend = MarketTrend.BEARISH
                else:
                    current_trend = MarketTrend.BEARISH

        # Sort events by index
        events.sort(key=lambda e: e.index)
        return events

    def _determine_trend(self, events: List[StructureEvent]) -> MarketTrend:
        if not events:
            return MarketTrend.UNKNOWN
        
        # Look at the last few events
        recent_events = events[-4:]
        bullish_signals = sum(1 for e in recent_events if e.type in [StructureEventType.HH, StructureEventType.HL])
        bearish_signals = sum(1 for e in recent_events if e.type in [StructureEventType.LH, StructureEventType.LL])
        
        if bullish_signals > bearish_signals:
            return MarketTrend.BULLISH
        elif bearish_signals > bullish_signals:
            return MarketTrend.BEARISH
        return MarketTrend.RANGING
