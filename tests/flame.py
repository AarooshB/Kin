"""A sampling profiler that writes a flame graph. No root access needed.

Every few milliseconds it records what each Python thread is doing. Native work
such as a model evaluation shows as the Python line that waits for it. Samples
of a thread that is only waiting for something to do are counted, not drawn."""
import collections
import html
import sys
import threading
import zlib
from pathlib import Path

IDLE = {("selectors.py", "select"), ("thread.py", "_worker"), ("threading.py", "wait")}


class Sampler(threading.Thread):
    def __init__(self, interval=0.005):
        super().__init__(daemon=True, name="sampler")
        self.interval, self.stacks, self.idle = interval, collections.Counter(), collections.Counter()
        self.total = collections.Counter()
        self.done = threading.Event()

    def run(self):
        while not self.done.wait(self.interval):
            names = {t.ident: t.name.split("_")[0] for t in threading.enumerate()}
            for ident, frame in sys._current_frames().items():
                if ident == self.ident:
                    continue
                name = names.get(ident, "native")
                self.total[name] += 1
                if (Path(frame.f_code.co_filename).name, frame.f_code.co_name) in IDLE:
                    self.idle[name] += 1
                    continue
                stack = []
                while frame:
                    code = frame.f_code
                    stack.append(f"{Path(code.co_filename).stem}.{code.co_name}")
                    frame = frame.f_back
                self.stacks[(name, *reversed(stack))] += 1

    def save(self, path, title):
        """Stop, then write `path` (SVG) and a folded stack file next to it."""
        self.done.set()
        self.join()
        Path(path).with_suffix(".folded").write_text(
            "".join(f"{';'.join(s)} {n}\n" for s, n in sorted(self.stacks.items())))
        idle = ", ".join(f"{name} {100 * self.idle[name] / count:.0f}% idle" for name, count in self.total.items())
        Path(path).write_text(draw(self.stacks, f"{title} · {idle}"))


def draw(stacks, title, width=1200, row=16):
    tree = [0, {}]
    for stack, count in stacks.items():
        node = tree
        node[0] += count
        for name in stack:
            node = node[1].setdefault(name, [0, {}])
            node[0] += count
    boxes, deepest = [], 0

    def walk(node, x, depth):
        nonlocal deepest
        for name, child in sorted(node[1].items()):
            size = child[0] / tree[0] * width
            if size >= 0.5:
                deepest = max(deepest, depth)
                boxes.append((x, depth, size, name, child[0]))
                walk(child, x, depth + 1)
            x += size
    walk(tree, 0, 0)
    height = (deepest + 1) * row + 30
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'font-family="Menlo, monospace" font-size="11"><rect width="100%" height="100%" fill="#fff"/>',
             f'<text x="4" y="18" font-size="13">{html.escape(title)} · {tree[0]} busy samples</text>']
    for x, depth, size, name, count in boxes:
        y = height - (depth + 1) * row
        shade = zlib.crc32(name.encode()) % 60
        label = name if len(name) * 7 < size - 4 else name[:max(0, int(size - 4) // 7 - 1)] + "…" if size > 30 else ""
        parts.append(f'<g><title>{html.escape(name)} {count} ({100 * count / tree[0]:.1f}%)</title>'
                     f'<rect x="{x:.1f}" y="{y}" width="{size - 0.3:.1f}" height="{row - 1}" '
                     f'fill="hsl({15 + shade},80%,{68 + shade % 12}%)"/>'
                     f'<text x="{x + 2:.1f}" y="{y + 11}">{html.escape(label)}</text></g>')
    return "".join(parts) + "</svg>"
