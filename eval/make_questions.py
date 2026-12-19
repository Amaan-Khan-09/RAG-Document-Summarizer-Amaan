"""Build and verify the evaluation question set (eval/questions.jsonl).

Every answerable question carries one or more *verbatim* gold evidence quotes
from the corpus. This script refuses to write the file unless every quote
occurs in its document (whitespace-normalised) and every "unanswerable"
question's tell-tale terms are really absent from the whole corpus.

Fields
  id, type            single | numeric | multi | unanswerable
  question
  gold                list of {"doc": "pep-3109.txt", "quote": "..."}   (empty if unanswerable)
  answer_keys         list of groups; a group is a list of acceptable strings.
                      An answer is *correct* iff every group has >=1 string
                      present (case-insensitive substring) in the answer.
  absent_terms        (unanswerable only) strings that must not occur in the corpus

Run:  python eval/make_questions.py
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
CORPUS = HERE / "corpus"


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def G(doc, quote):
    return {"doc": f"pep-{doc}.txt", "quote": quote}


Q = []


def single(qid, question, gold, keys, kind="single"):
    Q.append(dict(id=qid, type=kind, question=question, gold=gold, answer_keys=keys))


def unans(qid, question, absent):
    Q.append(dict(id=qid, type="unanswerable", question=question, gold=[],
                  answer_keys=[], absent_terms=absent))


# ---------------------------------------------------------------- single-fact
single("s01", "What function signature does PEP 3102 use as its example of a keyword-only argument placed after a varargs argument?",
       [G(3102, "def sortwords(*wordlist, case_sensitive=False): ...")], [["sortwords"], ["case_sensitive"]])
single("s02", "Why does PEP 3102 call keyword-only arguments that have no default 'required keyword' arguments?",
       [G(3102, "the only way to bind a value to a keyword-only argument is via keyword, such arguments are therefore 'required keyword' arguments")],
       [["keyword"], ["bind", "bound", "value"]])
single("s03", "Which presentation does PEP 3105 cite as listing the print statement among dubious language features?",
       [G(3105, "Guido's \"Python Regrets\" presentation")], [["Python Regrets"]])
single("s04", "Which existing framework inspired the dict views approach in PEP 3106?",
       [G(3106, "The approach is inspired by that taken in the Java Collections Framework")], [["Java Collections"]])
single("s05", "Which dict methods does PEP 3106 propose to remove?",
       [G(3106, "to remove the .iterkeys(), .itervalues() and .iteritems() methods")],
       [["iterkeys"], ["itervalues"], ["iteritems"]])
single("s06", "According to PEP 3107, how do function annotations take on meaning?",
       [G(3107, "The only way that annotations take on meaning is when they are interpreted by third-party libraries")],
       [["third-party", "third party"]])
single("s07", "Through which attribute are a function's annotations available once compiled, per PEP 3107?",
       [G(3107, "a function's annotations are available via the function's ``__annotations__`` attribute")],
       [["__annotations__"]])
single("s08", "What attribute does PEP 3109 use to translate the three-expression raise statement 'raise E, V, T'?",
       [G(3109, "exception objects in Python 3.x will possess a ``__traceback__`` attribute, admitting this translation of the three-expression ``raise`` statement")],
       [["__traceback__"]])
single("s09", "What happens to the target name of an 'except E as N' clause at the end of the except suite, according to PEP 3110?",
       [G(3110, "the target name is deleted at the end of the ``except`` suite")],
       [["delet"]])
single("s10", "Which function replaces the removed sys.exc_value, exc_type and exc_traceback attributes in PEP 3110?",
       [G(3110, "will be removed in favor of ``sys.exc_info()``")], [["exc_info"]])
single("s11", "What new built-in function does PEP 3114 introduce, and what does the iterator method next() get renamed to?",
       [G(3114, "that the ``next`` method be renamed to ``__next__``")], [["__next__"], ["next"]])
single("s12", "Which attribute does PEP 3115 invoke as a function before the evaluation of the class body?",
       [G(3115, "This attribute is named ``__prepare__``, which is invoked as a function before the evaluation of the class body")],
       [["__prepare__"]])
single("s13", "Does PEP 3115 require the __prepare__ result to be a full ordered dict implementation?",
       [G(3115, "This does not need to be a full 'ordered dict' implementation, but rather just a Python list of (key,value) pairs")],
       [["not", "no", "doesn't", "does not"], ["list"]])
single("s14", "What does PEP 3120 propose as the new default source encoding, and what was it before?",
       [G(3120, "This PEP proposes to change the default source encoding from ASCII to UTF-8")],
       [["UTF-8"], ["ASCII"]])
single("s15", "What did the source encoding change to in Python 2.0, and why?",
       [G(3120, "In Python 2.0, the source encoding changed to Latin-1 as a side effect of introducing Unicode")],
       [["Latin-1", "Latin 1"], ["Unicode"]])
single("s16", "How will PyObject_HEAD be changed by PEP 3123?",
       [G(3123, "PyObject_HEAD`` and ``PyObject_VAR_HEAD`` will be changed to not list all fields anymore, but list a single field of type")],
       [["single field", "one field", "ob_base"]])
single("s17", "Why are metaclasses unsuitable for some single-class uses, as PEP 3129 explains?",
       [G(3129, "metaclasses are inherited, whereas class decorators are not")], [["inherit"]])
single("s18", "Which assignment form does PEP 3132 say is valid for a lone starred target, given that '*a = range(5)' is an error?",
       [G(3132, "This, however, is valid syntax:: *a, = range(5)")], [["*a,"]])
single("s19", "Which attribute does the 'raise ... from' statement set in PEP 3134?",
       [G(3134, "A new ``raise ... from`` statement sets the ``__cause__`` attribute")], [["__cause__"]])
single("s20", "Which attribute holds implicitly chained exceptions in PEP 3134?",
       [G(3134, "the ``__context__`` attribute for implicitly chained exceptions")], [["__context__"]])
single("s21", "What does PEP 3135 say every function will have, so that super() works without arguments?",
       [G(3135, "Every function will have a cell named ``__class__`` that contains the class object that the function is defined in")],
       [["__class__"]])
single("s22", "Which numeric tower inspired the hierarchy in PEP 3141?",
       [G(3141, "The hierarchy is inspired by Scheme's numeric tower")], [["Scheme"]])
single("s23", "What new built-in function does PEP 3138 add?",
       [G(3138, "Add a new built-in function, ``ascii()``")], [["ascii"]])
single("s24", "Who proposed the patch that locked a bytes object via the buffer API, according to PEP 3137?",
       [G(3137, "Gregory P. Smith proposed a patch that would allow making a bytes object temporarily immutable")],
       [["Gregory", "Smith"]])
single("s25", "What directory name does PEP 3147 use for the byte-code cache directory?",
       [G(3147, "This directory will be called ``__pycache__``")], [["__pycache__"]])
single("s26", "Which two functions does PEP 3147 add to the imp package?",
       [G(3147, "``imp.cache_from_source(py_path)`` -> ``pyc_path`` * ``imp.source_from_cache(pyc_path)`` -> ``py_path``")],
       [["cache_from_source"], ["source_from_cache"]])
single("s27", "Which environment variable and command-line option stop pyc files from being written, per PEP 3147?",
       [G(3147, "When the environment variable ``$PYTHONDONTWRITEBYTECODE`` is set, or the ``-B`` option is given")],
       [["PYTHONDONTWRITEBYTECODE"], ["-B"]])
single("s28", "What top-level package namespace does PEP 3148 propose for the futures library?",
       [G(3148, "The proposed package would be called \"futures\" and would live in a new \"concurrent\" top-level package")],
       [["concurrent"]])
single("s29", "What does the ProcessPoolExecutor do when max_workers is None or not given in PEP 3148?",
       [G(3148, "If *max_workers* is ``None`` or not given then as many worker processes will be created as the machine has processors")],
       [["processor"]])
single("s30", "In which order does PEP 3149 say foo is looked up when imported as an extension module?",
       [G(3149, "foo.cpython-XYm.so foo.abi3.so foo.so")], [["abi3"], ["cpython"]])
single("s31", "Which new exception does PEP 3151 propose for failed operations on a child process (ECHILD)?",
       [G(3151, "``ChildProcessError``: operation on a child process failed (ECHILD)")], [["ChildProcessError"]])
single("s32", "Which errno values map to PermissionError in PEP 3151?",
       [G(3151, "``PermissionError``: trying to run an operation without the adequate access rights - for example filesystem permissions (EACCES, EPERM)")],
       [["EACCES"], ["EPERM"]])
single("s33", "Which attribute does PEP 3155 add to functions and classes?",
       [G(3155, "This PEP proposes the addition of a ``__qualname__`` attribute to functions and classes")], [["__qualname__"]])
single("s34", "Who is the author of PEP 3106?",
       [G(3106, "Title: Revamping dict.keys(), .values() and .items() Author: Guido van Rossum")], [["Guido"]])
single("s35", "Who is the author of PEP 3120?",
       [G(3120, "Author: Martin von Löwis")], [["Löwis", "Lowis", "Loewis"]])

# ------------------------------------------------------------------- numeric
single("n01", "To how many forms does PEP 3109 reduce the raise statement, and from how many?",
       [G(3109, "we can reduce the ``raise`` statement from four forms to two")],
       [["four", "4"], ["two", "2"]], kind="numeric")
single("n02", "In which month and year was PEP 3111 accepted by the BDFL?",
       [G(3111, "It was accepted by the BDFL in December 2006")], [["December"], ["2006"]], kind="numeric")
single("n03", "What is the value of EXT_SUFFIX in the sysconfig example given in PEP 3149?",
       [G(3149, "sysconfig.get_config_var('EXT_SUFFIX') '.cpython-32mu.so'")], [["cpython-32mu.so"]], kind="numeric")
single("n04", "On what date was PEP 3106 created?",
       [G(3106, "Created: 19-Dec-2006")], [["19"], ["Dec"], ["2006"]], kind="numeric")
single("n05", "On what date was PEP 3120 created?",
       [G(3120, "Created: 15-Apr-2007")], [["15"], ["Apr"], ["2007"]], kind="numeric")
single("n06", "On what date was PEP 3137 created?",
       [G(3137, "Created: 26-Sep-2007")], [["26"], ["Sep"], ["2007"]], kind="numeric")
single("n07", "What is the maximum number of starred expressions allowed in an unpacking target by PEP 3132?",
       [G(3132, "may contain at most one expression prepended with a single asterisk")], [["one", "1", "single"]], kind="numeric")

# ---------------------------------------------------------------- multi-doc
single("m01", "Which two PEPs both rely on a __traceback__ attribute on exception instances?",
       [G(3109, "exception objects in Python 3.x will possess a ``__traceback__`` attribute"),
        G(3134, "and the ``__traceback__`` attribute for the traceback")],
       [["3109"], ["3134"]], kind="multi")
single("m02", "Which PEP defines the __pycache__ layout for .pyc files, and which later PEP extends the idea to extension-module .so files?",
       [G(3147, "This directory will be called ``__pycache__``"),
        G(3149, "This PEP defines an adjunct feature which allows the co-location of extension module files (.so)")],
       [["3147"], ["3149"]], kind="multi")
single("m03", "Which PEP introduces 'raise ... from' and which PEP changes the 'except' clause so that the target name is deleted after the suite?",
       [G(3134, "A new ``raise ... from`` statement sets the ``__cause__`` attribute"),
        G(3110, "the target name is deleted at the end of the ``except`` suite")],
       [["3134"], ["3110"]], kind="multi")
single("m04", "Which PEP removes dict.iterkeys() and which PEP renames the iterator next() method?",
       [G(3106, "to remove the .iterkeys(), .itervalues() and .iteritems() methods"),
        G(3114, "that the ``next`` method be renamed to ``__next__``")],
       [["3106"], ["3114"]], kind="multi")
single("m05", "Which PEP adds class decorators and which PEP changes the metaclass declaration syntax to a keyword argument?",
       [G(3129, "This PEP proposes class decorators"),
        G(3115, "the syntax for specifying a metaclass is via a keyword argument in the list of base classes")],
       [["3129"], ["3115"]], kind="multi")
single("m06", "Which PEP introduces keyword-only arguments and which PEP introduces function annotations?",
       [G(3102, "The first change is to allow regular arguments to appear after a varargs argument"),
        G(3107, "a function's annotations are available via the function's ``__annotations__`` attribute")],
       [["3102"], ["3107"]], kind="multi")
single("m07", "Which PEP changes the default source encoding and which PEP changes how repr() treats non-ASCII characters?",
       [G(3120, "This PEP proposes to change the default source encoding from ASCII to UTF-8"),
        G(3138, "a wider range of characters, based on the Unicode standard, should be considered 'printable'")],
       [["3120"], ["3138"]], kind="multi")
single("m08", "Which PEP turns print into a function and which PEP adds a simple input built-in?",
       [G(3105, "The ``print`` statement has long appeared on lists of dubious language features"),
        G(3111, "It was accepted by the BDFL in December 2006")],
       [["3105"], ["3111"]], kind="multi")
single("m09", "Which PEP defines the numeric ABC hierarchy and which PEP defines the futures package?",
       [G(3141, "It proposes a hierarchy of ``Number :> Complex :> Real :> Rational :> Integral``"),
        G(3148, "This PEP proposes a design for a package that facilitates the evaluation of callables using threads and processes")],
       [["3141"], ["3148"]], kind="multi")
single("m10", "Which PEP adds __qualname__ and which PEP changes super() so that it needs no arguments?",
       [G(3155, "This PEP proposes the addition of a ``__qualname__`` attribute to functions and classes"),
        G(3135, "Every function will have a cell named ``__class__``")],
       [["3155"], ["3135"]], kind="multi")

# ------------------------------------------------------------- unanswerable
unans("u01", "What measured import-time speedup does PEP 3147 report for pyc repository directories?", ["speedup"])
unans("u02", "What is the median latency in milliseconds of submitting a task to PEP 3148's ThreadPoolExecutor?", ["latency", "milliseconds"])
unans("u03", "How many lines of C code does the reference patch for PEP 3123 change?", ["lines of C", "lines of code"])
unans("u04", "Which PEP introduced f-string literals, and what is its syntax?", ["f-string", "fstring", "formatted string literal"])
unans("u05", "What does PEP 3156 (asyncio) specify for the event loop interface?", ["asyncio", "event loop"])
unans("u06", "What does PEP 572 propose about assignment expressions?", ["walrus", "assignment expression"])
unans("u07", "What Windows registry key does PEP 3149 define for locating .so files?", ["registry"])
unans("u08", "What is the memory overhead, in bytes, of a PEP 3106 dict view object?", ["overhead", "memory footprint"])
unans("u09", "What exact release date was Python 3.0 final shipped on, according to PEP 3105?", ["December 3, 2008", "3-Dec-2008", "release date"])
unans("u10", "How does PEP 3151 handle exceptions raised by the garbage collector finalizer thread?", ["finalizer thread", "garbage collector"])
unans("u11", "Which GitHub issue number tracks the implementation of PEP 3138?", ["pull request", "bugs.python.org/issue9999"])
unans("u12", "What salary range does PEP 3111 offer to the contributors implementing input()?", ["salary"])


def main():
    docs = {p.name: norm(p.read_text(encoding="utf-8")) for p in CORPUS.glob("pep-*.txt")}
    if not docs:
        sys.exit("corpus is empty: run python eval/fetch_corpus.py first")
    allnorm = " ".join(docs.values()).lower()
    bad = 0
    for q in Q:
        for g in q["gold"]:
            if norm(g["quote"]) not in docs.get(g["doc"], ""):
                print(f"[{q['id']}] quote NOT FOUND in {g['doc']}: {g['quote'][:90]}")
                bad += 1
        for t in q.get("absent_terms", []):
            if t.lower() in allnorm:
                print(f"[{q['id']}] absent_term {t!r} IS present in corpus")
                bad += 1
    ids = [q["id"] for q in Q]
    assert len(ids) == len(set(ids)), "duplicate ids"
    if bad:
        sys.exit(f"{bad} verification failure(s); questions.jsonl NOT written")
    with open(HERE / "questions.jsonl", "w", encoding="utf-8") as f:
        for q in Q:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")
    kinds = {}
    for q in Q:
        kinds[q["type"]] = kinds.get(q["type"], 0) + 1
    print(f"OK: wrote {len(Q)} questions, all gold quotes verbatim in corpus. {kinds}")


if __name__ == "__main__":
    main()
