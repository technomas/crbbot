import json,logging,sys
from datetime import datetime,timezone
class JsonFormatter(logging.Formatter):
    def format(self,r):
        p={"ts":datetime.now(timezone.utc).isoformat(),"level":r.levelname,"logger":r.name,"message":r.getMessage()}
        if hasattr(r,"event"):p["event"]=r.event
        if hasattr(r,"context"):p["context"]=r.context
        return json.dumps(p,ensure_ascii=False)
def configure_logging(level=logging.INFO):
    root=logging.getLogger();root.handlers.clear();h=logging.StreamHandler(sys.stdout);h.setFormatter(JsonFormatter())
    root.addHandler(h);root.setLevel(level);return root
