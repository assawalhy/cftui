import re
from typing import Tuple, List


def _read_braces(s: str, start: int) -> Tuple[str, int]:
    if start >= len(s) or s[start] != '{':
        return None, start
    depth = 1
    i = start + 1
    while i < len(s) and depth > 0:
        if s[i] == '{': depth += 1
        elif s[i] == '}': depth -= 1
        i += 1
    if depth == 0:
        return s[start+1:i-1], i
    return None, start + 1


def _read_arg(s: str, start: int) -> Tuple[str, int]:
    if start >= len(s):
        return None, start
    if s[start] == '{':
        return _read_braces(s, start)
    if s[start] == '\\':
        j = start + 1
        while j < len(s) and s[j].isalpha():
            j += 1
        return s[start:j], j
    return s[start], start + 1


def latex_to_plain(s: str) -> str:
    """Convert a single LaTeX math expression to human-readable plain text."""
    result = []
    i = 0
    while i < len(s):
        if s[i] == '\\':
            j = i + 1
            while j < len(s) and s[j].isalpha():
                j += 1
            cmd = s[i+1:j]

            if not cmd and j < len(s):
                non_alpha = s[j]
                if non_alpha in ',!;:':
                    result.append(' ')
                    i = j + 1
                    continue
                else:
                    i = j
                    continue

            if cmd in ('operatorname', 'mathrm', 'mathbf', 'mathit', 'texttt', 'textbf', 'textnormal'):
                content, i = _read_braces(s, j)
                result.append(content if content else '')
            elif cmd in ('text', 'mbox'):
                content, i = _read_braces(s, j)
                result.append(content if content else '')
            elif cmd == 'displaystyle':
                i = j

            elif cmd == 'frac':
                num, i = _read_arg(s, j)
                den, i = _read_arg(s, i)
                if num and den:
                    num_p = latex_to_plain(num)
                    den_p = latex_to_plain(den)
                    num_wrap = f"({num_p})" if any(c in num_p for c in ' +-*/^([') else num_p
                    den_wrap = f"({den_p})" if any(c in den_p for c in ' +-*/^([') else den_p
                    result.append(f"{num_wrap} / {den_wrap}")
                else:
                    result.append('frac')
            elif cmd == 'sqrt':
                opt = None
                if j < len(s) and s[j] == '[':
                    k = s.find(']', j)
                    if k > j:
                        opt = s[j+1:k]
                        j = k + 1
                content, i = _read_arg(s, j)
                if content:
                    pc = latex_to_plain(content)
                    result.append(f"sqrt[{opt}]({pc})" if opt else f"sqrt({pc})")
                else:
                    result.append('sqrt')
            elif cmd == 'binom':
                n, i = _read_arg(s, j)
                k, i = _read_arg(s, i)
                if n and k:
                    result.append(f"C({latex_to_plain(n)},{latex_to_plain(k)})")

            elif cmd in ('sum', 'prod', 'int', 'iint', 'iiint', 'oint'):
                lower = None
                upper = None
                tmp = j
                while tmp < len(s) and s[tmp] == ' ':
                    tmp += 1
                if tmp < len(s) and s[tmp] == '_':
                    tmp += 1
                    lower, tmp = _read_arg(s, tmp)
                    while tmp < len(s) and s[tmp] == ' ':
                        tmp += 1
                    if tmp < len(s) and s[tmp] == '^':
                        tmp += 1
                        upper, tmp = _read_arg(s, tmp)
                elif tmp < len(s) and s[tmp] == '^':
                    tmp += 1
                    upper, tmp = _read_arg(s, tmp)
                    while tmp < len(s) and s[tmp] == ' ':
                        tmp += 1
                    if tmp < len(s) and s[tmp] == '_':
                        tmp += 1
                        lower, tmp = _read_arg(s, tmp)
                i = tmp
                name = {'sum': 'sum', 'prod': 'prod', 'int': 'int',
                        'iint': 'int', 'iiint': 'int', 'oint': 'int'}[cmd]
                if lower and upper:
                    result.append(f"{name}[{lower} to {upper}]")
                elif lower:
                    result.append(f"{name}[{lower}]")
                elif upper:
                    result.append(f"{name}[{upper}]")
                else:
                    result.append(name)

            elif cmd in ('lim', 'log', 'ln', 'lg', 'lb',
                         'sin', 'cos', 'tan', 'cot', 'sec', 'csc',
                         'sinh', 'cosh', 'tanh', 'coth',
                         'arcsin', 'arccos', 'arctan',
                         'gcd', 'lcm', 'max', 'min', 'inf', 'sup',
                         'det', 'deg', 'arg', 'ker', 'hom', 'Pr',
                         'exp', 'mod'):
                result.append(cmd)
                i = j

            elif cmd == 'to':
                result.append('to')
                i = j

            elif cmd in ('alpha', 'beta', 'gamma', 'delta', 'epsilon',
                         'zeta', 'eta', 'theta', 'iota', 'kappa',
                         'lambda', 'mu', 'nu', 'xi', 'omicron', 'pi',
                         'rho', 'sigma', 'tau', 'upsilon', 'phi',
                         'chi', 'psi', 'omega',
                         'varepsilon', 'vartheta', 'varpi', 'varrho',
                         'varsigma', 'varphi',
                         'Gamma', 'Delta', 'Theta', 'Lambda', 'Xi',
                         'Pi', 'Sigma', 'Phi', 'Psi', 'Omega',
                         'Upsilon', 'nabla', 'partial',
                         'ell', 'aleph', 'hbar', 'imath', 'jmath',
                         'Re', 'Im'):
                result.append(cmd)
                i = j

            elif cmd in ('le', 'leqslant', 'leqq'):
                result.append('<=')
                i = j
            elif cmd in ('ge', 'geqslant', 'geqq'):
                result.append('>=')
                i = j
            elif cmd in ('neq', 'ne'):
                result.append('!=')
                i = j
            elif cmd == 'equiv':
                result.append('===')
                i = j
            elif cmd in ('approx', 'simeq', 'cong', 'sim'):
                result.append('~=')
                i = j
            elif cmd == 'propto':
                result.append('prop')
                i = j

            elif cmd in ('subset', 'subseteq', 'subsetneq',
                         'supset', 'supseteq', 'supsetneq',
                         'in', 'notin', 'ni'):
                result.append(cmd)
                i = j

            elif cmd == 'lor' or cmd == 'vee':
                result.append('or')
                i = j
            elif cmd == 'land' or cmd == 'wedge':
                result.append('and')
                i = j
            elif cmd in ('cap', 'cup',
                         'oplus', 'ominus', 'otimes', 'oslash',
                         'odot', 'circ', 'bullet', 'star',
                         'diamond', 'triangle',
                         'sqcap', 'sqcup', 'amalg'):
                result.append(cmd)
                i = j

            elif cmd in ('neg', 'lnot'):
                result.append('not')
                i = j
            elif cmd == 'forall':
                result.append('for all')
                i = j
            elif cmd == 'exists':
                result.append('exists')
                i = j
            elif cmd == 'emptyset' or cmd == 'varnothing':
                result.append('empty')
                i = j
            elif cmd == 'prime':
                result.append("'")
                i = j

            elif cmd in ('rightarrow', 'Rightarrow', 'implies'):
                result.append('->')
                i = j
            elif cmd in ('leftarrow', 'Leftarrow'):
                result.append('<-')
                i = j
            elif cmd == 'leftrightarrow':
                result.append('<->')
                i = j
            elif cmd == 'iff':
                result.append('<=>')
                i = j
            elif cmd == 'therefore':
                result.append('=>')
                i = j
            elif cmd == 'because':
                result.append('<=')
                i = j

            elif cmd in ('times', 'cdot', 'otimes'):
                result.append('*')
                i = j
            elif cmd in ('dots', 'ldots', 'cdots', 'vdots', 'ddots'):
                result.append('...')
                i = j
            elif cmd == 'infty':
                result.append('inf')
                i = j
            elif cmd == 'pmod':
                content, i = _read_arg(s, j)
                result.append(f"(mod {content})" if content else '(mod)')

            elif cmd in ('lt', 'll'):
                result.append('<')
                i = j
            elif cmd in ('gt', 'gg'):
                result.append('>')
                i = j
            elif cmd in ('quad', 'qquad', 'colon', 'hline'):
                i = j
            elif cmd in ('small', 'large', 'Large', 'LARGE', 'huge', 'Huge',
                         'big', 'Big', 'bigg', 'Bigg', 'bigl', 'bigr',
                         'Bigl', 'Bigr', 'left', 'right',
                         'lbrace', 'rbrace', 'lbrack', 'rbrack',
                         'lvert', 'rvert', 'lfloor', 'rfloor',
                         'lceil', 'rceil', 'langle', 'rangle',
                         'vert', 'Vert', 'lgroup', 'rgroup',
                         'lmoustache', 'rmoustache',
                         'backslash'):
                i = j
            elif cmd == 'not':
                result.append('not ')
                i = j
            elif cmd in ('boxed', 'overline', 'underline', 'widehat', 'widetilde', 'tilde', 'hat', 'bar', 'vec', 'dot', 'ddot'):
                content, i = _read_arg(s, j)
                result.append(content if content else '')
            elif cmd == 'color':
                _, i = _read_braces(s, j)
                content, i = _read_braces(s, i)
                result.append(content if content else '')
            elif cmd == 'textcolor':
                _, i = _read_braces(s, j)
                content, i = _read_braces(s, i)
                result.append(content if content else '')
            elif cmd in ('label', 'tag', 'nonumber'):
                i = j
            elif cmd == 'newline' or cmd == 'linebreak' or cmd == 'cr':
                result.append('\n')
                i = j
            elif cmd == ' ':
                result.append(' ')
                i = j
            elif cmd == 'over':
                result.append(' / ')
                i = j
            else:
                i = j

        elif s[i] == '{':
            content, i = _read_braces(s, i)
            if content:
                result.append(latex_to_plain(content))
        elif s[i] == '}':
            i += 1
        elif s[i] == '$':
            i += 1
        elif s[i] in ' \t':
            if result and result[-1] != ' ':
                result.append(' ')
            i += 1
        elif s[i] == '^':
            content, i = _read_arg(s, i + 1)
            if content:
                pc = latex_to_plain(content)
                result.append(f"^{pc}" if len(pc) == 1 else f"^({pc})")
            else:
                result.append('^')
                i += 1
        elif s[i] == '_':
            content, i = _read_arg(s, i + 1)
            if content:
                pc = latex_to_plain(content)
                if len(pc) == 1 and pc.isalnum():
                    result.append(f"_{pc}")
                else:
                    result.append(f"_({pc})")
            else:
                result.append('_')
                i += 1
        elif s[i] == '~':
            result.append(' ')
            i += 1
        else:
            result.append(s[i])
            i += 1

    text = ''.join(result)
    text = re.sub(r' {2,}', ' ', text).strip()
    return text


def process_math_text(text: str) -> Tuple[str, List[List[str]]]:
    """Convert all math expressions in text to plain text.
    Returns (full_plain_text, [[latex_inner, plain_math], ...])"""
    pattern = re.compile(r'(\${3}[^$]+\${3}|\${2}[^$]+\${2})')
    parts = pattern.split(text)

    result_parts = []
    exprs = []

    for part in parts:
        if not part:
            continue
        m = re.match(r'^\${3}([^$]+)\${3}$|^\${2}([^$]+)\${2}$', part)
        if m:
            inner = m.group(1) or m.group(2)
            plain_math = latex_to_plain(inner)
            exprs.append([inner, plain_math])
            result_parts.append(plain_math)
        else:
            result_parts.append(part)

    return ''.join(result_parts), exprs
