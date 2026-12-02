"""Finite diagnostic: collect a yielding finalizer during virtual hub-switch lookup.

This makes the reported allocation/GC window deterministic; it is a controlled
trigger, not the unchanged original workload or a natural-GC frequency test.
"""
import gc
import gevent
from gevent.hub import Hub, Waiter
from gevent._hub_local import set_hub


class CollectingHub(Hub):
    armed = False
    collected = False

    def __getattribute__(self, name):
        if name == 'switch' and super().__getattribute__('armed'):
            self.armed = False
            self.collected = True
            gc.collect()
        return super().__getattribute__(name)


class X:
    def __init__(self):
        self.link = self

    def __del__(self):
        gevent.hub.sleep()


hub = CollectingHub()
set_hub(hub)
gc.disable()
sentinel = object()


def worker():
    X()
    waiter = Waiter(hub)
    hub.loop.run_callback(waiter.switch, sentinel)
    hub.armed = True
    assert waiter.get() is sentinel
    assert hub.collected


a = gevent.spawn(worker)
a.get()
assert a.successful()
print('CONTROLLED_COMPLETED')
