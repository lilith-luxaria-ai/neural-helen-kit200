# -*- coding: utf-8 -*-
"""
戦いの果てのヘレン ゲーム化試作 v0.1
- キャラ/スキル検証(作成ポイント100、基本式、オプションコスト)
- プランDSLパーサ+評価器(plan-dsl-spec.md フェーズ1範囲)
- カウント式戦闘エンジン(同時行動/オーバーキルジャッジ/オーバータイムジャッジ/回復/炎熱/凍結/吸収/防御無視/反射/沈黙/混乱/暗闇/毒)
- 2026-12-19 統合: 沈黙は2026-12-15再定義の形(構え技1つを……0/0/5化・選択可)、状態異常は2026-12-11処理定義(板602)、割り算は仕様どおり切り捨て(2026-12-19裁定)
"""
import math, re, sys
from fractions import Fraction

OPTION_COST = {"防御無視":3, "回復":3, "炎熱":3, "凍結":2, "沈黙":5, "吸収":3, "反射":5, "混乱":3, "暗闇":3, "毒":3}
# ---------- キャラクター ----------
class Skill:
    def __init__(self, name, atk, dfn, weight, options):
        self.name, self.atk, self.defense, self.weight, self.options = name, atk, dfn, weight, options
    def has(self, opt): return opt in self.options

class Character:
    def __init__(self, name, hp, intel, tech, skills, plan_text):
        self.name, self.hp_max, self.intel, self.tech = name, hp, intel, tech
        self.skill_count_raw = len(skills)
        self.skills = {s.name: s for s in skills}
        self.plan_text = plan_text

def def_cost(dfn):  # 防御コスト = 切り上げ(防御/1.5)
    return -(-dfn * 2 // 3) if dfn % 3 == 0 else math.ceil(Fraction(dfn, 1) / Fraction(3, 2))

def validate_character(c, target=100):
    errs = []
    if c.hp_max < 2 or c.hp_max % 2 != 0: errs.append(f"HP {c.hp_max}: 2以上の偶数でなければならない")
    if c.intel < 1: errs.append(f"知性 {c.intel}: 1以上でなければならない")
    if c.tech < 1: errs.append(f"技術 {c.tech}: 1以上でなければならない")
    pts = Fraction(c.hp_max, 2) + c.intel * 3 + c.tech * 10
    if pts != target: errs.append(f"作成ポイント {pts} != {target}")
    if c.skill_count_raw != len(c.skills): errs.append("スキル名が重複している")
    if len(c.skills) > c.intel: errs.append(f"スキル数 {len(c.skills)} > 知性 {c.intel}")
    for s in c.skills.values():
        if s.atk < 0: errs.append(f"{s.name}: 攻撃力 {s.atk} が負")
        if s.defense < 0: errs.append(f"{s.name}: 防御力 {s.defense} が負")
        if s.weight < 1: errs.append(f"{s.name}: ウェイト {s.weight} は1以上でなければならない")
        if s.defense % 3 == 2: errs.append(f"{s.name}: 防御力 {s.defense} は作れない値(防御は3kか3k+1のみ)")
        if len(s.options) != len(set(s.options)): errs.append(f"{s.name}: オプションが重複している")
        for o in s.options:
            if o not in OPTION_COST: errs.append(f"{s.name}: 使えないオプション {o}")
        cost = sum(OPTION_COST[o] for o in s.options if o in OPTION_COST)
        base_atk = Fraction(s.atk)
        if "回復" in s.options:
            if s.atk % 3 != 0: errs.append(f"{s.name}: 回復の攻撃力(回復量)は3の倍数でなければならない")
            base_atk = Fraction(s.atk * 2, 3)
        lhs = base_atk + def_cost(s.defense)
        rhs = (s.weight - cost) * c.tech
        if lhs != rhs: errs.append(f"スキル {s.name}: 基本式不一致 {base_atk}+{def_cost(s.defense)}={lhs} != ({s.weight}-{cost})x{c.tech}={rhs}")
        if "防御無視" in s.options and s.defense != 0: errs.append(f"{s.name}: 防御無視は防御0必須")
        if "回復" in s.options and s.defense != 0: errs.append(f"{s.name}: 回復は防御0必須")
        if "反射" in s.options:
            if s.atk != 0: errs.append(f"{s.name}: 反射は攻撃力0必須")
            if len(s.options) > 1: errs.append(f"{s.name}: 反射は他のオプションと複合できない")
            if target < 200: errs.append(f"{s.name}: 反射は200帯でのみ使用可能")
    return errs

def load_character(path):
    name, hp, intel, tech, skills, plan_lines, in_plan = None, None, None, None, [], [], False
    for raw in open(path, encoding="utf-8"):
        line = raw.rstrip("\n")
        if line.startswith("プラン:"): in_plan = True; continue
        if in_plan: plan_lines.append(line); continue
        if line.startswith("名前 "): name = line[3:].strip()
        elif line.startswith("性能 "):
            m = re.match(r"性能 HP(\d+)/知(\d+)/技(\d+)", line)
            if not m: raise ValueError(f"性能行の形式が不正: {line}")
            hp, intel, tech = int(m.group(1)), int(m.group(2)), int(m.group(3))
        elif line.startswith("スキル "):
            body = line[4:].strip()
            # Ticket skill names may contain spaces.
            label, stats = body.split("/", 1)
            body = "skill/" + stats
            parts = body.split(" ")
            spec = parts[0].split("/")
            opts = parts[1:] if len(parts) > 1 else []
            skills.append(Skill(label, int(spec[1]), int(spec[2]), int(spec[3]), opts))
    return Character(name, hp, intel, tech, skills, "\n".join(plan_lines))

# ---------- DSLトークナイザ ----------
KEYWORDS = set()
def tokenize(text):
    text = text.replace("×", "*").replace("÷", "/").replace("＝", "=").replace("　", " ")
    text = text.replace("以上", " 以上 ").replace("以下", " 以下 ")  # 範囲記法のキーワードは必ず独立トークンにする
    toks, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch.isspace(): i += 1; continue
        two = text[i:i+2]
        if two in (">=", "<=", "!="): toks.append(two); i += 2; continue
        if ch in "><=+-*/(),.": toks.append(ch); i += 1; continue
        j = i
        if ch.isdigit():
            while j < len(text) and text[j].isdigit(): j += 1
        else:
            while j < len(text) and not text[j].isspace() and text[j] not in "><=+-*/(),.×÷＝":
                j += 1
        toks.append(text[i:j]); i = j
    out = []
    for t in toks:
        if t == "x":  # キット表記の乗算記号(単独トークンの x は * として扱う)
            out.append("*")
        elif t.endswith("でない") and t[:-3] in OPTION_COST:
            out.append(t[:-3]); out.append("でない")
        elif re.fullmatch(r"が\d+", t):
            out.append("が"); out.append(t[1:])
        else:
            out.append(t)
    return out

# ---------- DSLパーサ (ASTはタプル) ----------
class Parser:
    def __init__(self, toks, class_names=frozenset()):
        self.toks, self.pos = toks, 0
        self.class_names = class_names
    def peek(self): return self.toks[self.pos] if self.pos < len(self.toks) else None
    def next(self): t = self.peek(); self.pos += 1; return t
    def expect(self, t):
        got = self.next()
        if got != t: raise ValueError(f"期待 {t} / 実際 {got}")
    def parse(self):
        e = self.parse_or()
        if self.peek() is not None: raise ValueError(f"余分なトークン: {self.peek()}")
        return e
    def parse_or(self):
        e = self.parse_and()
        while self.peek() == "または": self.next(); e = ("or", e, self.parse_and())
        return e
    def parse_and(self):
        e = self.parse_not()
        while self.peek() == "かつ": self.next(); e = ("and", e, self.parse_not())
        return e
    def parse_not(self):
        if self.peek() == "でない": self.next(); return ("not", self.parse_not())
        e = self.parse_cmp()
        while self.peek() == "でない": self.next(); e = ("not", e)
        return e
    def _range_ahead(self):
        # 現在位置から「値 以上/以下」が始まるか先読みする
        i = self.pos
        if i >= len(self.toks): return False
        t = self.toks[i]
        if re.fullmatch(r"\d+", t):
            return i + 1 < len(self.toks) and self.toks[i + 1] in ("以上", "以下")
        if t == "(":
            depth = 0
            while i < len(self.toks):
                if self.toks[i] == "(": depth += 1
                elif self.toks[i] == ")":
                    depth -= 1
                    if depth == 0: break
                i += 1
            return i + 1 < len(self.toks) and self.toks[i + 1] in ("以上", "以下")
        # 名前(.名前)* の後が 以上/以下
        j = i
        while j + 2 < len(self.toks) and self.toks[j + 1] == ".":
            j += 2
        return j + 1 < len(self.toks) and self.toks[j + 1] in ("以上", "以下")
    def parse_cmp(self):
        # 分類チェック: <パス> は <分類名>.<カテゴリ>
        save = self.pos
        try:
            segs = [self.next()]
            while self.peek() == ".": self.next(); segs.append(self.next())
            if self.peek() == "は":
                self.next()
                cname = self.next(); self.expect("."); cat = self.next()
                return ("classis", segs, cname, cat)
            raise ValueError("not classis")
        except Exception:
            self.pos = save
        # スキルスコープ用: <分類名> = <カテゴリ>
        if self.peek() is not None and self.pos + 2 < len(self.toks) and self.toks[self.pos + 1] == "=" and self.toks[self.pos] in self.class_names:
            cname = self.next(); self.next(); cat = self.next()
            return ("classis_scope", cname, cat)
        e = self.parse_arith()
        if self.peek() == "が": self.next()
        if self._range_ahead():
            conds = []
            while self._range_ahead():
                bound = self.parse_term()
                kind = self.next()
                conds.append(("cmp", ">=" if kind == "以上" else "<=", e, bound))
            out = conds[0]
            for c in conds[1:]: out = ("and", out, c)
            return out
        if self.peek() in (">=", "<=", ">", "<", "=", "!="):
            op = self.next(); return ("cmp", op, e, self.parse_arith())
        return e
    def parse_arith(self):
        e = self.parse_term()
        while self.peek() in ("+", "-"): op = self.next(); e = ("bin", op, e, self.parse_term())
        return e
    def parse_term(self):
        e = self.parse_factor()
        while self.peek() in ("*", "/"): op = self.next(); e = ("bin", op, e, self.parse_factor())
        return e
    def parse_factor(self):
        t = self.peek()
        if t is None: raise ValueError("式が途中で終わっている")
        if t == "(": self.next(); e = self.parse_or(); self.expect(")"); return e
        if t == "-": self.next(); return ("bin", "-", ("num", Fraction(0)), self.parse_factor())
        if re.fullmatch(r"\d+", t): self.next(); return ("num", Fraction(int(t)))
        if t in ("最大", "最小", "合計", "個数", "存在する", "すべて"):
            kind = self.next(); self.expect("(")
            side = self.next(); self.expect("."); self.expect("習得スキル")
            cond = None
            if self.peek() == "ただし": self.next(); cond = self.parse_or()
            prop = None
            if kind in ("最大", "最小", "合計"):
                self.expect("の"); prop = self.next()
            self.expect(")")
            return ("set", kind, side, cond, prop)
        if t in ("使用回数", "無ダメージ回数", "連続使用回数", "行動回数"):
            kind = self.next(); self.expect("("); side = self.next()
            skill = None
            if self.peek() == ",": self.next(); skill = self.next()
            self.expect(")")
            return ("hist", kind, side, skill)
        if t in ("切り上げ", "切り捨て"):
            kind = self.next(); self.expect("("); e = self.parse_arith(); self.expect(")")
            return ("round", kind, e)
        # パス or 名前 (ドット連結)
        segs = [self.next()]
        while self.peek() == ".": self.next(); segs.append(self.next())
        return ("path", segs)

def parse_plan(text):
    defs, rules = {}, []
    classes = {}
    class_names = set()
    _sec = None
    for _raw in text.splitlines():
        _l = _raw.strip()
        if _l == "定義:": _sec = "def"; continue
        if _l == "ルール:": _sec = "rule"; continue
        if _sec == "def" and _l.startswith("分類 "):
            class_names.add(_l[len("分類 "):].strip().rstrip(":："))
    section = None
    cur_class = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line: continue
        if line == "定義:": section = "def"; cur_class = None; continue
        if line == "ルール:": section = "rule"; cur_class = None; continue
        if section == "def" and line.startswith("分類 "):
            cur_class = line[len("分類 "):].strip().rstrip(":：")
            classes[cur_class] = []
            continue
        if section == "def" and cur_class is not None:
            cname, expr = line.split("=", 1)
            cname, expr = cname.strip(), expr.strip()
            classes[cur_class].append((cname, None if expr == "それ以外" else Parser(tokenize(expr), class_names).parse()))
            continue
        if section == "def":
            name, expr = line.split("=", 1)
            name = name.strip()
            RESERVED = {"攻撃力","防御力","ウェイト","残りウェイト","自分","相手","経過カウント"} | set(OPTION_COST)
            if name in RESERVED: raise ValueError(f"定義名 {name} は予約語と衝突する")
            defs[name] = Parser(tokenize(expr.strip()), class_names).parse()
        elif section == "rule":
            m = re.match(r"(\d+)\.\s*(.*)", line)
            body = m.group(2)
            if body.startswith("無条件"):
                rules.append((None, body[len("無条件"):].strip()))
            else:
                assert body.startswith("もし"), body
                cond_text, skill = body[len("もし"):].rsplit("なら", 1)
                rules.append((Parser(tokenize(cond_text.strip()), class_names).parse(), skill.strip()))
        else:
            raise ValueError(f"節の外の行: {line}")
    if not rules: raise ValueError("ルールがない")
    if rules[-1][0] is not None: raise ValueError("最後のルールが無条件でない")
    return defs, rules, classes

# ---------- プランの静的検証 (H-4) ----------
def _walk(node):
    yield node
    for x in node[1:]:
        if isinstance(x, tuple):
            yield from _walk(x)

def validate_plan(c):
    """投稿時点で弾くための静的検証。エラーメッセージのリストを返す。"""
    errs = []
    if len(c.plan_text) > 1000:
        errs.append(f"プランが1000文字を超えている({len(c.plan_text)}文字)")
    try:
        defs, rules, classes = parse_plan(c.plan_text)
    except Exception as e:
        return errs + [f"プランの構文エラー: {e}"]
    for cond, skill in rules:
        if skill not in c.skills:
            errs.append(f"ルールの行動先 {skill} は習得スキルにない")
    # 定義の循環チェック
    graph = {}
    for name, ast in defs.items():
        refs = set()
        for n in _walk(ast):
            if n[0] == "path" and len(n[1]) == 1 and n[1][0] in defs:
                refs.add(n[1][0])
        graph[name] = refs
    state = {}
    def dfs(u, stack):
        state[u] = 1
        for v in graph.get(u, ()):
            if state.get(v) == 1:
                errs.append(f"定義が循環している: {' -> '.join(stack + [u, v])}")
                return
            if state.get(v, 0) == 0:
                dfs(v, stack + [u])
        state[u] = 2
    for name in defs:
        if state.get(name, 0) == 0:
            dfs(name, [])
    # 分類定義の条件は対象スキルの値と定数だけ(戦況参照の禁止)
    for cname, entries in classes.items():
        for cat, cond in entries:
            if cond is None: continue
            for n in _walk(cond):
                if n[0] == "path":
                    head = n[1][0]
                    if head in ("自分", "相手", "経過カウント"):
                        errs.append(f"分類 {cname} の条件で戦況({head})を参照している")
    # パスの静的検査: 実行時に解決できないパスを検算で弾く
    _STAT = ("HP", "最大HP", "技術", "知性", "回復使用済み", "毒", "混乱", "暗闇")
    _STANCE = ("なし", "攻撃力", "防御力", "ウェイト", "残りウェイト")
    def _path_ok(segs, in_scope):
        if not segs: return False
        h = segs[0]
        if len(segs) == 1:
            return h == "経過カウント" or h in defs or (in_scope and (h in SKILL_PROPS or h in OPTIONS))
        if len(segs) == 2:
            if h in ("自分", "相手"): return segs[1] in _STAT
            if h == "対象": return in_scope and (segs[1] in SKILL_PROPS or segs[1] in OPTIONS)
            if h in c.skills: return segs[1] in SKILL_PROPS
            return False
        if len(segs) == 3:
            return h in ("自分", "相手") and segs[1] == "構え" and (segs[2] in _STANCE or segs[2] in OPTIONS)
        return False
    def _path_walk(node, in_scope):
        bad = []
        if isinstance(node, (tuple, list)):
            if isinstance(node, tuple) and node and node[0] == "path":
                if not _path_ok(list(node[1]), in_scope):
                    bad.append("プランのパス " + ".".join(node[1]) + " は使えません")
                return bad
            if isinstance(node, tuple) and node and node[0] == "set":
                if len(node) > 3 and node[3] is not None:
                    bad += _path_walk(node[3], True)
                return bad
            for x in node:
                bad += _path_walk(x, in_scope)
        return bad
    _perrs = []
    for _ast in defs.values():
        _perrs += _path_walk(_ast, False)
    for _cond, _skill in rules:
        _perrs += _path_walk(_cond, False)
    for _entries in classes.values():
        for _cat, _cond in _entries:
            if _cond is not None:
                _perrs += _path_walk(_cond, True)
    errs += list(dict.fromkeys(_perrs))
    return errs

# ---------- 評価 ----------
class Ctx:
    """fighter視点の評価コンテキスト"""
    def __init__(self, battle, me, opp):
        self.b = battle; self.me = me; self.opp = opp; self.defmemo = {}
    def fighter(self, side): return self.me if side == "自分" else self.opp

def eval_expr(node, ctx, skill_scope=None):
    k = node[0]
    if k == "num": return node[1]
    # Unknown reads invalidate the entire rule, including negations.
    if k == "bin":
        a, b = eval_expr(node[2], ctx, skill_scope), eval_expr(node[3], ctx, skill_scope)
        if node[1] == "+": return a + b
        if node[1] == "-": return a - b
        if node[1] == "*": return a * b
        if b == 0: return Fraction(0)
        return Fraction(int(Fraction(a, b)))  # 仕様: 割り算は明示がない限り切り捨て (2026-12-19 マスター裁定)
    if k == "cmp":
        a, b = eval_expr(node[2], ctx, skill_scope), eval_expr(node[3], ctx, skill_scope)
        op = node[1]
        return {">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b, "=": a == b, "!=": a != b}[op]
    if k == "and": return bool(eval_expr(node[1], ctx, skill_scope)) and bool(eval_expr(node[2], ctx, skill_scope))
    if k == "or": return bool(eval_expr(node[1], ctx, skill_scope)) or bool(eval_expr(node[2], ctx, skill_scope))
    if k == "not": return not bool(eval_expr(node[1], ctx, skill_scope))
    if k == "round":
        v = eval_expr(node[2], ctx, skill_scope)
        return Fraction(math.ceil(v)) if node[1] == "切り上げ" else Fraction(math.floor(v))
    if k == "classis":
        target = eval_skill_ref(node[1], ctx)
        return classify(ctx, node[2], target) == node[3]
    if k == "classis_scope":
        if skill_scope is None: raise ValueError("分類スコープ外での使用")
        return classify(ctx, node[1], skill_scope) == node[2]
    if k == "path": return eval_path(node[1], ctx, skill_scope)
    if k == "set":
        _, kind, side, cond, prop = node
        f = ctx.fighter(side)
        pool = list(f.skills.values())
        if cond is not None:
            pool = [s for s in pool if bool(eval_expr(cond, ctx, s))]
        if kind == "存在する": return len(pool) > 0
        if kind == "すべて": return all(bool(eval_expr(cond, ctx, s)) for s in f.skills.values()) if cond is not None else True
        if kind == "個数": return Fraction(len(pool))
        vals = [Fraction(getattr(s, {"攻撃力": "atk", "防御力": "defense", "ウェイト": "weight"}[prop])) for s in pool]
        if not vals: return Fraction(0)
        if kind == "最大": return max(vals)
        if kind == "最小": return min(vals)
        return sum(vals, Fraction(0))
    if k == "hist":
        _, kind, side, skill = node
        f = ctx.fighter(side)
        if kind == "行動回数": return Fraction(f.hist_actions)
        if skill in f.sealed: raise HiddenRead
        if kind == "使用回数": return Fraction(f.hist_use.get(skill, 0))
        if kind == "無ダメージ回数": return Fraction(f.hist_nodmg.get(skill, 0))
        if kind == "連続使用回数": return Fraction(f.hist_streak if f.hist_last == skill else 0)
    raise ValueError(f"未知のノード {node}")

SKILL_PROPS = {"攻撃力": "atk", "防御力": "defense", "ウェイト": "weight"}
OPTIONS = set(OPTION_COST)

class HiddenRead(Exception):
    pass

def visible_true(cond, ctx):
    try:
        return bool(eval_expr(cond, ctx))
    except HiddenRead:
        ctx.defmemo.clear()
        return False

def eval_path(segs, ctx, skill_scope):
    if skill_scope is not None and segs[0] == "対象" and len(segs) == 2:
        if segs[1] in SKILL_PROPS: return Fraction(getattr(skill_scope, SKILL_PROPS[segs[1]]))
        if segs[1] in OPTIONS: return segs[1] in skill_scope.options
    if skill_scope is not None and len(segs) == 1:
        s0 = segs[0]
        if s0 in SKILL_PROPS: return Fraction(getattr(skill_scope, SKILL_PROPS[s0]))
        if s0 in OPTIONS: return s0 in skill_scope.options
    head = segs[0]
    if head == "経過カウント": return Fraction(ctx.b.elapsed)
    if head in ("自分", "相手"):
        f = ctx.fighter(head)
        rest = segs[1:]
        if rest == ["HP"] and ctx.b.elapsed < ctx.me.dark_until:
            raise HiddenRead
        if head == "相手" and rest[0] == "構え" and ctx.b.elapsed < ctx.me.confused_until:
            raise HiddenRead
        if rest == ["HP"]: return Fraction(f.hp)
        if rest == ["毒"]: return f.poison > 0
        if rest == ["混乱"]: return ctx.b.elapsed < f.confused_until
        if rest == ["暗闇"]: return ctx.b.elapsed < f.dark_until
        if rest == ["最大HP"]: return Fraction(f.hp_max_cur)
        if rest == ["技術"]: return Fraction(f.char.tech)
        if rest == ["知性"]: return Fraction(f.char.intel)
        if rest == ["回復使用済み"]: return f.hist_used_recovery
        if rest and rest[0] == "構え":
            r = f.readied
            if rest[1] == "なし": return r is None
            if r is None:
                if rest[1] in OPTIONS: return False
                return Fraction(0)
            sk = r["skill"]
            if rest[1] == "攻撃力": return Fraction(r["atk"])
            if rest[1] == "防御力": return Fraction(sk.defense)
            if rest[1] == "ウェイト": return Fraction(sk.weight)
            if rest[1] == "残りウェイト": return Fraction(r["remain"])
            if rest[1] in OPTIONS: return rest[1] in sk.options
        raise ValueError(f"未知のパス {segs}")
    # 自分の習得スキル名.プロパティ(相手のスキル名の直接参照は不可)
    for f in (ctx.me,):
        if head in f.char.skills and len(segs) == 2 and segs[1] in SKILL_PROPS:
            if head in f.sealed: raise HiddenRead
            return Fraction(getattr(f.char.skills[head], SKILL_PROPS[segs[1]]))
    # 定義名
    if len(segs) == 1 and head in ctx.me.defs:
        if head in ctx.defmemo: return ctx.defmemo[head]
        ctx.defmemo[head] = None  # 循環検出(簡易)
        v = eval_expr(ctx.me.defs[head], ctx)
        ctx.defmemo[head] = v
        return v
    if len(segs) == 1 and head in OPTIONS and skill_scope is not None:
        return head in skill_scope.options
    raise ValueError(f"解決できない名前 {segs}")


def eval_skill_ref(segs, ctx):
    """相手.構え / 自分.構え からスキルオブジェクトを返す(なしはNone)"""
    if len(segs) == 2 and segs[1] == "構え" and segs[0] in ("自分", "相手"):
        f = ctx.fighter(segs[0])
        return f.readied["skill"] if f.readied else None
    raise ValueError(f"分類の対象にできない参照 {segs}")

def classify(ctx, cname, skill):
    if skill is None: return None
    entries = ctx.me.classes.get(cname)
    if entries is None: raise ValueError(f"未定義の分類 {cname}")
    for cat, cond in entries:
        if cond is None: return cat
        if bool(eval_expr(cond, ctx, skill)): return cat
    return None

# ---------- 戦闘エンジン ----------
class Fighter:
    def __init__(self, char):
        self.confused_until = self.dark_until = self.poison = 0
        self.applications = {"混乱":0, "暗闇":0, "毒":0}
        self.ticks = 0
        self.selected = {}
        self.char = char
        self.skills = char.skills.copy()  # 元の名前をスロットのキーとして保持
        self.hp = char.hp_max; self.hp_max_cur = char.hp_max
        self.readied = None
        self.defs, self.rules, self.classes = parse_plan(char.plan_text)
        self.hist_use, self.hist_nodmg = {}, {}
        self.hist_actions = 0; self.hist_last = None; self.hist_streak = 0
        self.hist_used_recovery = False
        self.sealed = set()  # 沈黙した技の元の名前
        self.reflect_used = False  # この構えで反射を発動済みか

    def select_skill(self, predicate=None):
        """名前以外の条件で現在の枠を検索。条件なしなら先頭枠。"""
        return next((s for s in self.skills.values()
                     if predicate is None or predicate(s)), None)


class Battle:
    def __init__(self, a, b):
        self.end_reason = None
        self.f = [Fighter(a), Fighter(b)]
        self.elapsed = 0; self.log = []; self.simul_streak = 0
        self.dmg_dealt = [0, 0]; self.heal_done = [0, 0]; self.actions = [0, 0]

    def ready(self, idx):
        r, line = self._choose(idx)
        self.f[idx].readied = r
        self.f[idx].reflect_used = False
        self.log.append(line)

    def ready_both(self):
        # 戦闘開始時と同時行動後は、両者とも「相手は何も構えていない」状態で参照する
        r0, l0 = self._choose(0)
        r1, l1 = self._choose(1)
        self.f[0].readied, self.f[1].readied = r0, r1
        self.f[0].reflect_used = self.f[1].reflect_used = False
        self.log.append(l0); self.log.append(l1)

    def _eff_atk(self, sk):
        if sk.has("炎熱"):
            return math.floor(Fraction(sk.atk * (100 + self.elapsed), 100))
        return sk.atk

    def _choose(self, idx):
        r, line = self._plan(idx)
        f = self.f[idx]
        name = r["skill"].name
        f.selected[name] = f.selected.get(name, 0) + 1
        return r, line

    def _plan(self, idx):
        me, opp = self.f[idx], self.f[1 - idx]
        ctx = Ctx(self, me, opp)
        for cond, skill_name in me.rules:
            if skill_name in me.sealed: continue
            if cond is None or visible_true(cond, ctx):
                if callable(skill_name):
                    sk = me.select_skill(skill_name)
                    if sk is None: continue
                else:
                    sk = me.skills[skill_name]
                atk = self._eff_atk(sk)
                note = f" 炎熱 (カウント{self.elapsed})" if sk.has("炎熱") else ""
                return {"skill": sk, "remain": sk.weight, "atk": atk}, f"{me.char.name}(HP{me.hp}) {sk.name}/{atk}/{sk.defense}/{sk.weight}{' ' + ' '.join(sk.options) if sk.options else ''}{note}"
        sk = me.select_skill()
        atk = self._eff_atk(sk)
        return {"skill": sk, "remain": sk.weight, "atk": atk}, f"{me.char.name}(HP{me.hp}) {sk.name}/{atk}/{sk.defense}/{sk.weight} (自動選択)"

    def compute_hit(self, atk_f, def_f):
        """atk_fが行動し、def_fの現在の構えに当たる場合のダメージと内訳"""
        sk = atk_f.readied["skill"]
        if sk.has("回復"): return 0, 0  # 回復は別処理
        raw = atk_f.readied["atk"]
        dfn = 0 if sk.has("防御無視") else (def_f.readied["skill"].defense if def_f.readied else 0)
        return max(0, raw - dfn), raw


    def compute_reflect(self, atk_f, def_f, raw):
        """def_fの構えが反射のとき、atk_fへの反射ダメージと発動有無を返す。
        プレイヤー版(2026-12-08決定): 軽減分=min(実効攻撃力, 反射側の防御力)、
        反射ダメージ = max(0, floor(軽減分x0.75) - 攻撃側スキルの防御力)。
        1回の構えにつき最初の1撃のみ。副次効果は発生しない。"""
        if def_f.readied is None or def_f.reflect_used: return 0, False
        rsk = def_f.readied["skill"]
        if not rsk.has("反射"): return 0, False
        ask = atk_f.readied["skill"]
        if ask.has("防御無視") or ask.has("回復"): return 0, False
        mitigated = min(raw, rsk.defense)
        if mitigated <= 0: return 0, False
        def_f.reflect_used = True
        return max(0, math.floor(Fraction(mitigated * 3, 4)) - ask.defense), True

    def apply_seal(self, atk_f, def_f, dmg):
        sk = atk_f.readied["skill"] if atk_f.readied else None
        if sk is None or not sk.has("沈黙") or dmg <= 0: return
        r = def_f.readied
        if not r: return
        name = r["skill"].name
        if name in def_f.sealed or def_f.skills.get(name) is not r["skill"]:
            return
        def_f.sealed.add(name)
        sealed = Skill("……", 0, 0, 5, [])
        def_f.skills[name] = sealed
        # 同時発動済みの攻撃と付随効果には遡及しない。
        if r["remain"] > 0:
            r.update(skill=sealed, atk=0, remain=min(5, r["remain"]))
        self.log.append(f"{def_f.char.name}のスキル {name} が沈黙した！")

    def act_single(self, idx):
        me, opp = self.f[idx], self.f[1 - idx]
        sk = me.readied["skill"]
        self.record_use(me, sk)
        if sk.has("回復"):
            heal = me.readied["atk"]
            me.hp = min(me.hp_max_cur, me.hp + heal)
            self.heal_done[idx] += heal; self.actions[idx] += 1
            self.log.append(f"{me.char.name}の{sk.name}、{heal}回復！")
            me.readied = None
            return
        dmg, raw = self.compute_hit(me, opp)
        opp.hp -= dmg
        self.dmg_dealt[idx] += dmg; self.actions[idx] += 1
        refl, refl_fired = self.compute_reflect(me, opp, raw)
        refl_name = opp.readied["skill"].name if refl_fired else None
        if refl_fired:
            me.hp -= refl
            self.dmg_dealt[1 - idx] += refl
        if sk.has("凍結") and dmg > 0:
            opp.hp_max_cur = max(0, opp.hp_max_cur - dmg)
            if opp.hp > opp.hp_max_cur: opp.hp = opp.hp_max_cur
        self.apply_seal(me, opp, dmg)
        if sk.has("吸収") and dmg > 0:
            me.hp = min(me.hp_max_cur, me.hp + dmg)
            self.log.append(f"{me.char.name}は{dmg}吸収した！")
        if sk.atk > 0 and dmg == 0: me.hist_nodmg[sk.name] = me.hist_nodmg.get(sk.name, 0) + 1
        self.log.append(f"{me.char.name}の{sk.name}、{opp.char.name}に{dmg}ダメージ！" + (" 最大HPも減少した！" if sk.has("凍結") and dmg > 0 else ""))
        if refl_fired:
            self.log.append(f"{opp.char.name}の{refl_name}が反射！ {me.char.name}に{refl}ダメージ！")
        me.readied = None

    def record_use(self, f, sk):
        f.hist_use[sk.name] = f.hist_use.get(sk.name, 0) + 1
        f.hist_actions += 1
        if f.hist_last == sk.name: f.hist_streak += 1
        else: f.hist_last, f.hist_streak = sk.name, 1
        if sk.has("回復"): f.hist_used_recovery = True

    def judge(self, reason):
        a, b = self.f
        if a.hp == b.hp:
            self.log.append(f"結果: {reason}、同値のため引き分け")
            return "draw"
        w = a if a.hp > b.hp else b
        self.log.append(f"結果: {reason}、勝利者 {w.char.name}")
        return w.char.name

    def finish_effects(self, actors, hits):
        # Dec 11 definitions. Tick only poison held before this action.
        for i in actors:
            f = self.f[i]
            if f.poison:
                f.hp -= 5
                f.poison -= 1
                f.ticks += 1
        for target, skill, damage in hits:
            if damage <= 0:
                continue
            for opt in target.applications:
                if skill.has(opt):
                    target.applications[opt] += 1
                    if opt == "混乱":
                        target.confused_until = self.elapsed + 10
                    elif opt == "暗闇":
                        target.dark_until = self.elapsed + 30
                    else:
                        target.poison = 5

    def check_end(self):
        a, b = self.f
        if a.hp <= 0 or b.hp <= 0:
            self.end_reason = "KO"
            if a.hp <= 0 and b.hp <= 0:
                return self.judge("オーバーキルジャッジ")
            winner = b if a.hp <= 0 else a
        else:
            return None
        self.log.append(f"結果: {self.end_reason} ({self.elapsed}カウント)、勝利者 {winner.char.name}")
        return winner.char.name

    def run(self):
        self.ready_both()
        while True:
            rems = [f.readied["remain"] for f in self.f]
            dt = min(rems)
            if self.elapsed + dt > 1000:
                self.elapsed = 1000
                self.end_reason = "judge"
                return self.judge("オーバータイムジャッジ(1000カウント)")
            self.elapsed += dt
            for f in self.f: f.readied["remain"] -= dt
            self.log.append(f"{dt}カウント経過")
            actors = [i for i, f in enumerate(self.f) if f.readied["remain"] == 0]
            if len(actors) == 2:
                self.simul_streak += 1
                a, b = self.f
                sk_a, sk_b = a.readied["skill"], b.readied["skill"]
                self.record_use(a, sk_a); self.record_use(b, sk_b)
                # ダメージを先に、回復を後に。その間は終了判定なし
                dmg_b, raw_a = self.compute_hit(a, b)  # bへのダメージ
                dmg_a, raw_b = self.compute_hit(b, a)  # aへのダメージ
                refl_b, refl_b_fired = self.compute_reflect(a, b, raw_a)  # bの反射→aへ
                refl_a, refl_a_fired = self.compute_reflect(b, a, raw_b)  # aの反射→bへ
                b.hp -= dmg_b + refl_a; a.hp -= dmg_a + refl_b
                self.dmg_dealt[0] += dmg_b + refl_a; self.dmg_dealt[1] += dmg_a + refl_b
                self.actions[0] += 1; self.actions[1] += 1
                if sk_a.has("凍結") and dmg_b > 0:
                    b.hp_max_cur = max(0, b.hp_max_cur - dmg_b); b.hp = min(b.hp, b.hp_max_cur)
                if sk_b.has("凍結") and dmg_a > 0:
                    a.hp_max_cur = max(0, a.hp_max_cur - dmg_a); a.hp = min(a.hp, a.hp_max_cur)
                self.log.append(f"同時行動！ {a.char.name}の{sk_a.name}、{b.char.name}に{dmg_b}ダメージ！ / {b.char.name}の{sk_b.name}、{a.char.name}に{dmg_a}ダメージ！")
                if refl_a_fired: self.log.append(f"{a.char.name}の{a.readied['skill'].name}が反射！ {b.char.name}に{refl_a}ダメージ！")
                if refl_b_fired: self.log.append(f"{b.char.name}の{b.readied['skill'].name}が反射！ {a.char.name}に{refl_b}ダメージ！")
                self.apply_seal(a, b, dmg_b); self.apply_seal(b, a, dmg_a)
                for f, sk, dmg in ((a, sk_a, dmg_b), (b, sk_b, dmg_a)):
                    if sk.has("回復"):
                        heal = f.readied["atk"]
                        f.hp = min(f.hp_max_cur, f.hp + heal)
                        self.heal_done[0 if f is a else 1] += heal
                        self.log.append(f"{f.char.name}の{sk.name}、{heal}回復！")
                    if sk.has("吸収") and dmg > 0:
                        f.hp = min(f.hp_max_cur, f.hp + dmg)
                        self.log.append(f"{f.char.name}は{dmg}吸収した！")
                    if sk.atk > 0 and dmg == 0 and not sk.has("回復"): f.hist_nodmg[sk.name] = f.hist_nodmg.get(sk.name, 0) + 1
                self.finish_effects(actors, [(b, sk_a, dmg_b), (a, sk_b, dmg_a)])
                a.readied = b.readied = None
            else:
                self.simul_streak = 0
                i = actors[0]
                skill = self.f[i].readied["skill"]
                damage, _ = self.compute_hit(self.f[i], self.f[1-i])
                self.act_single(i)
                self.finish_effects(actors, [(self.f[1-i], skill, damage)])
            winner = self.check_end()
            if winner is not None:
                return winner
            if self.elapsed >= 1000:
                self.end_reason = "judge"
                return self.judge("オーバータイムジャッジ(1000カウント)")
            if len(actors) == 2:
                self.ready_both()
            else:
                self.ready(actors[0])


def format_summary(battle, winner):
    a, b = battle.f
    lines = [f"結果: {winner} / 経過{battle.elapsed}カウント"]
    for i, f in enumerate((a, b)):
        lines.append(f"  {f.char.name}: 残HP {f.hp}/{f.char.hp_max}、与ダメージ {battle.dmg_dealt[i]}、回復 {battle.heal_done[i]}、行動 {battle.actions[i]}回")
    return "\n".join(lines)

def main():
    base = "/home/hatch/workspace/xhelen-game/chars/"
    chars = {n: load_character(base + n + ".txt") for n in ("kadoma", "hasha", "suriya")}
    print("== バリデーション ==")
    ok = True
    for c in chars.values():
        errs = validate_character(c)
        print(f"{c.name}: {'OK' if not errs else errs}")
        ok = ok and not errs
    # 炎熱カナリア: 火の螺子130を累計55で構える -> 201
    canary = math.floor(Fraction(130 * (100 + 55), 100))
    print(f"炎熱カナリア: 130@(count55) = {canary} (期待201) {'OK' if canary == 201 else 'NG'}")
    print()
    for x, y in (("kadoma", "hasha"), ("suriya", "kadoma"), ("suriya", "hasha")):
        b = Battle(chars[x], chars[y])
        winner = b.run()
        print(f"== {chars[x].name} vs {chars[y].name} -> {winner} (経過{b.elapsed}カウント) ==")
        print("\n".join(b.log))
        print()

if __name__ == "__main__":
    main()
