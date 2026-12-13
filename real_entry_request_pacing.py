"""Advisory retry scheduling, never cached eligibility or trading authority."""
from collections import OrderedDict
from threading import Lock
import math,time

REVISION=1


class EntrySearchPacing:
    def __init__(self,spacing=.75,*,capacity=128,monotonic=time.monotonic):
        if not isinstance(spacing,(int,float)) or not math.isfinite(spacing) or not 0<=spacing<=1:
            raise ValueError('ENTRY_SEARCH_SPACING_INVALID')
        self.spacing=spacing;self.capacity=capacity;self.monotonic=monotonic
        self._lock=Lock();self._until=OrderedDict();self.skipped=0

    def due(self,key):
        if not self._lock.acquire(blocking=False):return False
        try:
            until=self._until.get(key)
            if until is not None and self.monotonic()<until:
                self.skipped+=1;return False
            if until is not None:self._until.pop(key,None)
            return True
        finally:self._lock.release()

    def unavailable(self,key):
        if not self._lock.acquire(blocking=False):return
        try:
            self._until[key]=self.monotonic()+self.spacing;self._until.move_to_end(key)
            while len(self._until)>self.capacity:self._until.popitem(last=False)
        finally:self._lock.release()

    def status(self):
        if not self._lock.acquire(blocking=False):return dict(revision=REVISION,busy=True)
        try:return dict(revision=REVISION,spacing=self.spacing,tracked=len(self._until),skipped=self.skipped)
        finally:self._lock.release()
