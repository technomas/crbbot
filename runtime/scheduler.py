import time
class IntervalScheduler:
    def __init__(self,interval_seconds,clock=time.monotonic,sleeper=time.sleep):
        if interval_seconds<=0:raise ValueError("interval_seconds must be positive")
        self.interval=interval_seconds;self.clock=clock;self.sleep=sleeper
    def run_once(self,job):return job()
    def run_forever(self,job,stop=None):
        while True:
            started=self.clock();job()
            if stop and stop():return
            self.sleep(max(0,self.interval-(self.clock()-started)))
