import gevent.monkey
gevent.monkey.patch_all()

class X:
    def __init__(self):
        # need this for GC
        self.link = self

    def __del__(self):
        gevent.hub.sleep()

def loop():
  i = 0
  while True:
    print(f'iteration {i}')
    i += 1
    X()
    gevent.hub.sleep()

a = gevent.spawn(loop)
# uncomment this if you want loop() greenlet to stuck
# b = gevent.spawn(gevent.hub.sleep, 100000000000000000)
a.join()
