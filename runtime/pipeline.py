from dataclasses import dataclass
from runtime.signals import SignalIdentity,SignalRegistry

@dataclass
class PipelineResult:
    status:str
    symbol:str
    signal:dict|None=None
    reason:str|None=None

class SignalPipeline:
    """Phase 7 gatekeeper.

    If a data_feed is supplied, it is used before the analyzer. Production
    Phase 9C can inject an analyzer that owns its canonical data acquisition;
    in that case data_feed is intentionally None.
    """
    def __init__(self,data_feed,analyzer,signal_registry=None,health=None):
        self.data_feed=data_feed
        self.analyzer=analyzer
        self.registry=signal_registry or SignalRegistry()
        self.health=health

    def scan_symbol(self,symbol,timeframes=("15m","1h","4h","1d","1w"),limit=300,now_ms=None):
        if self.health:self.health.scan_started()
        try:
            market = (self.data_feed.fetch(symbol,timeframes=timeframes,limit=limit,now_ms=now_ms)
                      if self.data_feed is not None else None)
            result=self.analyzer(symbol,market)
            if result is None:
                if self.health:self.health.scan_success()
                return PipelineResult("NO_SIGNAL",symbol,reason="Analyzer returned no signal")
            signal=result.to_dict() if hasattr(result,"to_dict") else dict(result)
            if not signal.get("approved",False):
                if self.health:self.health.scan_success()
                return PipelineResult("REJECTED",symbol,signal,signal.get("decision","Signal not approved"))
            plan=signal.get("trade_plan") or signal
            identity=SignalIdentity(
                symbol,
                str(plan.get("direction","LONG")),
                float(plan["entry"]),
                float(plan["stop_loss"]),
                float(plan["tp1"]),
                int(signal.get("source_candle") or plan.get("source_candle") or now_ms or 0),
            )
            if not self.registry.accept(identity):
                if self.health:self.health.scan_success()
                return PipelineResult("DUPLICATE_OR_COOLDOWN",symbol,signal,"Signal rejected by deduplication/cooldown")
            if self.health:
                self.health.signal_generated(); self.health.scan_success()
            signal["signal_identity"]=identity.key()
            signal["_identity_obj"]=identity
            return PipelineResult("APPROVED",symbol,signal)
        except Exception as e:
            if self.health:self.health.scan_failed(str(e))
            raise

    def mark_sent(self,signal):
        identity=signal.get("_identity_obj") if isinstance(signal,dict) else None
        if identity is not None:
            self.registry.mark_sent(identity)
        if self.health:self.health.signal_sent()
