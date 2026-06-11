import re
from pathlib import Path


_CHARS = '$@B%8&WM#*oahkbdpqwmZO0QLCJUYXzcvunxrjft/\\|()1{}[]?-_+~<>i!lI;:,"^\'`.'


def _normalize_for_mathtext(s: str) -> str:
    """Normalize LaTeX commands to mathtext-compatible equivalents."""
    s = re.sub(r'\\le(?!q)', lambda m: r'\leq', s)
    s = re.sub(r'\\ge(?!q)', lambda m: r'\geq', s)
    s = re.sub(r'\\neq(?!u)', lambda m: r'\ne', s)
    s = re.sub(r'\\operatorname\{([^}]+)\}', lambda m: r'\mathrm{' + m.group(1) + '}', s)
    s = re.sub(r'\\text\{([^}]+)\}', lambda m: r'\mathrm{' + m.group(1) + '}', s)
    s = re.sub(r'\\pmod\{([^}]+)\}', lambda m: r'\ (\mathrm{mod}\ ' + m.group(1) + ')', s)
    s = re.sub(r'\\bmod', lambda m: r'\mod', s)
    s = re.sub(r'\\limits', lambda m: '', s)
    s = re.sub(r'\\implies', lambda m: r'\Rightarrow', s)
    return s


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
        normalized = _normalize_for_mathtext(latex_str)
        fig, ax = plt.subplots(figsize=(10, 1.8))
        ax.axis('off')
        ax.text(0.5, 0.5, f'${normalized}$',
                fontsize=64, ha='center', va='center', color='white',
                usetex=False, fontfamily='serif', fontweight='bold')
        plt.savefig(out_path, dpi=300, bbox_inches='tight',
                    transparent=True, pad_inches=0.02)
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
        bbox = img.getbbox()
        if bbox:
            img = img.crop(bbox)
        w, h = img.size
        ratio = h / w
        new_w = max_width
        new_h = max(1, int(new_w * ratio * 0.5))
        new_h = min(new_h, 24)
        # Threshold then resize with nearest neighbor to preserve shape
        px = img.load()
        for y in range(h):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a >= 30:
                    px[x, y] = (255, 255, 255, 255)
                else:
                    px[x, y] = (0, 0, 0, 0)
        img = img.resize((new_w, new_h), PILImage.NEAREST)

        lines = []
        for y in range(new_h):
            line = ''
            for x in range(new_w):
                r, g, b, a = img.getpixel((x, y))
                if a < 128:
                    line += ' '
                    continue
                char = '#'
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
