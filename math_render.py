from pathlib import Path


_CHARS = '$@B%8&WM#*oahkbdpqwmZO0QLCJUYXzcvunxrjft/\\|()1{}[]?-_+~<>i!lI;:,"^\'`.'


def render_latex_image(latex_str: str, out_path: str) -> bool:
    """Render a LaTeX expression to a PNG image using matplotlib mathtext."""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    try:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig, ax = plt.subplots(figsize=(8, 2))
        ax.axis('off')
        ax.text(0.5, 0.5, f'${latex_str}$',
                fontsize=28, ha='center', va='center',
                usetex=False, fontfamily='serif')
        plt.savefig(out_path, dpi=200, bbox_inches='tight',
                    transparent=True, pad_inches=0.1)
        plt.close(fig)
        return True
    except Exception:
        return False


def img_to_ascii(img_path: str, max_width: int = 60, truecolor: bool = False) -> str:
    """Convert an image to colored ASCII art."""
    try:
        from PIL import Image as PILImage
    except ImportError:
        return ''
    try:
        img = PILImage.open(img_path).convert('RGBA')
        w, h = img.size
        ratio = h / w
        new_w = max_width
        new_h = max(1, int(new_w * ratio * 0.45))
        new_h = min(new_h, 20)
        img = img.resize((new_w, new_h), PILImage.LANCZOS)

        lines = []
        for y in range(new_h):
            line = ''
            for x in range(new_w):
                r, g, b, a = img.getpixel((x, y))
                if a < 128:
                    line += ' '
                    continue
                brightness = (0.299 * r + 0.587 * g + 0.114 * b) / 255
                ci = min(int(brightness * len(_CHARS)), len(_CHARS) - 1)
                char = _CHARS[ci]
                if truecolor:
                    line += f'\033[38;2;{r};{g};{b}m{char}\033[0m'
                else:
                    color = _rgb_to_8ansi(r, g, b)
                    line += f'\033[{color}m{char}\033[0m'
            lines.append(line)
        return '\n'.join(lines)
    except Exception:
        return ''


def _rgb_to_8ansi(r: int, g: int, b: int) -> str:
    colors = [
        (0, 0, 0), (255, 0, 0), (0, 255, 0), (255, 255, 0),
        (0, 0, 255), (255, 0, 255), (0, 255, 255), (255, 255, 255),
    ]
    best = min(range(8), key=lambda i:
               (r - colors[i][0])**2 + (g - colors[i][1])**2 + (b - colors[i][2])**2)
    return str(30 + best)


def detect_terminal_caps() -> dict:
    import os
    term = os.environ.get('TERM', '').lower()
    colorterm = os.environ.get('COLORTERM', '').lower()
    images = 'kitty' in term
    truecolor = 'truecolor' in colorterm or '24bit' in colorterm
    return {'images': images, 'truecolor': truecolor}
