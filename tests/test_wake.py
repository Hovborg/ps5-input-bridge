"""A fake PS5 on 127.0.0.1. Nothing reaches a real one."""
import socket
import threading
import unittest

from ps5_input_bridge import wake

CONF = ("[registered_hosts]\n1\\rp_regist_key=@ByteArray(1a2b3c4d\\0\\0\\0\\0\\0\\0\\0\\0)\n1\\server_nickname=PS5\n"
        "2\\rp_regist_key=\"@ByteArray(11111111)\"\n2\\server_nickname=Other\nsize=2\n")


class FakePS5:
    def __init__(self, answer=b"620 Server Standby", wakes_after=1):
        self.answer, self.wakes_after, self.got = answer, wakes_after, []
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 0))
        self.address = self.s.getsockname()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                data, sender = self.s.recvfrom(2048)
            except OSError:
                return
            if data.startswith(b"WAKEUP"):
                self.got.append(data)
                if len(self.got) == self.wakes_after:
                    self.answer = b"200 Ok"
            elif self.answer:
                self.s.sendto(b"HTTP/1.1 " + self.answer + b"\nhost-id:x\n", sender)


class WakeTest(unittest.TestCase):
    def run_it(self, ps5, key=lambda: 7):
        self.addCleanup(ps5.s.close)
        self.said = []
        return wake.wake(ps5.address, key, self.said.append, give_up=.5, repeat=.1, look=.02, answer=.1)

    def test_from_rest_mode(self):
        p = FakePS5()
        self.assertEqual((self.run_it(p), p.got, len(self.said)), (wake.AWAKE, [wake.wake_signal(7)], 2))

    def test_a_console_that_is_on_is_left_alone(self):
        p = FakePS5(b"200 Ok")
        self.assertEqual((self.run_it(p), p.got, self.said), (wake.AWAKE, [], []))

    def test_without_an_answer_nothing_is_sent(self):
        for answer in (None, b"500 Err"):
            p = FakePS5(answer)
            self.assertEqual((self.run_it(p), p.got), (wake.NO_ANSWER, []))

    def test_the_signal_is_repeated_and_it_gives_up(self):
        p = FakePS5(wakes_after=3)
        self.assertEqual((self.run_it(p), len(p.got)), (wake.AWAKE, 3))
        self.assertEqual(self.run_it(FakePS5(wakes_after=99)), wake.STILL_ASLEEP)

    def test_without_a_key(self):
        p = FakePS5()
        self.assertEqual((self.run_it(p, lambda: None), p.got), (wake.NO_KEY, []))

    def test_finding_the_key(self):
        only = CONF.split("2\\")[0]
        self.assertEqual(wake.find_key(CONF), 0x1a2b3c4d)
        self.assertEqual(wake.find_key(CONF, "Other"), 0x11111111)
        self.assertIsNone(wake.find_key(CONF, "Unknown"))  # two consoles, and none of them is the right one
        self.assertEqual(wake.find_key(only, "Unknown"), 0x1a2b3c4d)
        self.assertIsNone(wake.find_key("[General]\nversion=1\n"))
        self.assertIsNone(wake.find_key(only.replace("1a2b3c4d", "not-hex!")))
        self.assertIsNone(wake.read_key("/does/not/exist", "PS5"))


if __name__ == "__main__":
    unittest.main()
