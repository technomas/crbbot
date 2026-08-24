from dataclasses import dataclass,field
import time
@dataclass
class HealthState:
    started_at:float=field(default_factory=time.time); scans_total:int=0; scans_failed:int=0
    signals_generated:int=0; signals_sent:int=0; data_errors:int=0; exchange_errors:int=0
    last_success_at:float|None=None; last_error:str|None=None
    def scan_started(self):self.scans_total+=1
    def scan_success(self):self.last_success_at=time.time()
    def scan_failed(self,m):self.scans_failed+=1;self.last_error=m
    def signal_generated(self):self.signals_generated+=1
    def signal_sent(self):self.signals_sent+=1
    def data_error(self,m):self.data_errors+=1;self.last_error=m
    def exchange_error(self,m):self.exchange_errors+=1;self.last_error=m
    def snapshot(self):return self.__dict__.copy()
