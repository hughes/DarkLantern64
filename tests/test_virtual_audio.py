"""Verify the Ares audio command transport without a GPU or sound device."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from tools import smoke_ares
from tools.virtual_audio import Command, Decoder, RATE, listen, render_replay


class TransportTests(unittest.TestCase):
    def test_split_records_and_same_tick_impacts(self):
        decoder = Decoder()
        records = (b"DL64 boot_ok\r\nDL64 audio1 reset\r\nDL64 audio1 4 4 120 -250 999 1\r\n"
                   b"DL64 audio1 4 1 700 0 0 0\nDL64 audio1 reset\nDL64 audio1 1 3 650 1 1100 0\n")
        result = [cmd for byte in records for cmd in decoder.feed(bytes([byte]))]
        self.assertEqual(result, [None, Command(4, 4, 120, -250, 999, 1), Command(4, 1, 700, 0, 0, 0),
                                  None, Command(1, 3, 650, 1, 1100, 0)])

    def test_reject_bad_commands(self):
        for bad in (b"1 2", b"1 1 100 0 1 1", b"2 0 1 10 3 0", b"2 1 1001 1 3 0",
                    b"2 1 100 1001 3 0", b"2 3 100 1 -1 0", b"3 1 1 1 1 2"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                list(Decoder().feed(b"DL64 audio1 reset\nDL64 audio1 2 2 1000 0 0 0\nDL64 audio1 " + bad + b"\n"))
        with self.assertRaises(ValueError):
            list(Decoder().feed(b"DL64 audio1 1 1 700 0 0 0\n"))

    def test_live_control_and_output(self):
        process = Mock(returncode=0)
        process.poll.side_effect = [None, None, 0]
        stream, room = Mock(), Mock()
        stream.write.side_effect = [False, True]
        source = BytesIO(b"DL64 audio1 reset\nDL64 audio1 5 4 120 -200 2330 1\n")
        self.assertEqual(listen(process, source, room, stream), (1, 1))
        room.reset.assert_called_once()
        room.trigger.assert_called_once_with(4, .12, -.2, 2.33, 1)
        self.assertEqual(stream.write.call_count, 2)

    def test_tick_positions_do_not_drift(self):
        room = Mock()
        room.render.side_effect = lambda n: bytes(4 * n)
        commands = [Command(t, 1, 700, 0, 0, 0) for t in (1, 2, 3, 4, 61, 61)]
        self.assertEqual(len(render_replay(room, commands, 90)), 4 * (RATE * 3 + RATE // 2))
        self.assertEqual([call.args[0] for call in room.render.call_args_list[:-1]], [0, 533, 533, 534, 30400, 0])

    def test_interactive_settings_preserve_bindings_in_private_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = root / "source.bml"
            text = "Nintendo64\n  Input\n    Gamepad\n      A: my-key\nHotkeys\n  Pause: my-pause\n"
            settings.write_text(text)
            private, _ = smoke_ares.isolate_settings(settings, root, 8, interactive=True)
            self.assertIn("A: my-key", private.read_text())
            self.assertIn("Pause: my-pause", private.read_text())
            self.assertEqual(settings.read_text(), text)
