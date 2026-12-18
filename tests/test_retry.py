import unittest

from agent_reliability.checks.retry import check_js, check_python


def py(code):
    return sorted(f.rule for f in check_python(code, "x.py"))


def js(code):
    return sorted(f.rule for f in check_js(code, "x.js"))


class PythonLoops(unittest.TestCase):
    def test_no_delay_in_a_counted_loop(self):
        self.assertEqual(py("""
def f():
    for i in range(3):
        try:
            return call()
        except Exception:
            pass
"""), ["RTY001"])

    def test_no_delay_and_no_limit(self):
        self.assertEqual(py("""
def f():
    while True:
        try:
            return call()
        except Exception:
            continue
"""), ["RTY001", "RTY004"])

    def test_fixed_delay_with_no_limit(self):
        self.assertEqual(py("""
import time
def f():
    while True:
        try:
            return call()
        except Exception:
            time.sleep(1)
"""), ["RTY002", "RTY004"])

    def test_variable_delay_without_jitter(self):
        self.assertEqual(py("""
import time
def f():
    d = 1
    for i in range(5):
        try:
            return call()
        except Exception:
            time.sleep(d)
            d *= 2
"""), ["RTY003"])

    def test_good_loop_is_clean(self):
        self.assertEqual(py("""
import random, time
def f():
    d = 0.5
    for i in range(5):
        try:
            return call()
        except Exception:
            if i == 4:
                raise
            time.sleep(d + random.random())
            d *= 2
"""), [])

    def test_give_up_check_bounds_a_while_true(self):
        self.assertEqual(py("""
import time, random
def f(deadline):
    while True:
        try:
            return call()
        except Exception:
            if time.time() > deadline:
                raise
            time.sleep(random.random())
"""), [])

    def test_async_sleep_counts(self):
        self.assertEqual(py("""
import asyncio
async def f():
    for i in range(3):
        try:
            return await call()
        except Exception:
            await asyncio.sleep(1)
"""), ["RTY002"])

    def test_loop_over_items_is_not_a_retry(self):
        self.assertEqual(py("""
def f(items):
    for x in items:
        try:
            handle(x)
        except Exception:
            continue
"""), [])

    def test_loop_over_range_of_items_without_success_exit_is_not_a_retry(self):
        self.assertEqual(py("""
def f(items):
    for i in range(len(items)):
        try:
            handle(items[i])
        except Exception:
            log(i)
"""), [])

    def test_range_of_len_walks_items_not_attempts(self):
        self.assertEqual(py("""
def f(items):
    for i in range(len(items)):
        try:
            return handle(items[i])
        except Exception:
            pass
"""), [])

    def test_handler_that_raises_is_not_a_retry(self):
        self.assertEqual(py("""
def f():
    for i in range(3):
        try:
            return call()
        except Exception:
            raise
"""), [])

    def test_nested_function_is_judged_alone(self):
        self.assertEqual(py("""
def outer():
    for i in range(3):
        def inner():
            time.sleep(1)
        try:
            return call()
        except Exception:
            pass
"""), ["RTY001"])

    def test_bad_syntax_is_skipped(self):
        self.assertEqual(py("def (:\n"), [])

    def test_line_points_at_the_loop(self):
        found = check_python("x = 1\nfor i in range(3):\n    try:\n        break\n    except Exception:\n        pass\n", "x.py")
        self.assertEqual([f.line for f in found], [2])


class JavaScriptLoops(unittest.TestCase):
    def test_fixed_delay_forever(self):
        self.assertEqual(js("""
async function g(){ while(true){ try { return await call(); } catch(e){ await new Promise(r=>setTimeout(r,1000)); } } }
"""), ["RTY002", "RTY004"])

    def test_no_delay(self):
        self.assertEqual(js("""
async function h(){ for(let i=0;i<3;i++){ try { return await call(); } catch(e){ } } }
"""), ["RTY001"])

    def test_good_loop_is_clean(self):
        self.assertEqual(js("""
async function k(){ for(let i=0;i<5;i++){ try { return await call(); } catch(e){ if(i===4) throw e; await sleep(2**i*100+Math.random()*50);} } }
"""), [])

    def test_catch_that_throws_is_not_a_retry(self):
        self.assertEqual(js("""
async function k(){ for(let i=0;i<5;i++){ try { return await call(); } catch(e){ throw e; } } }
"""), [])

    def test_loop_over_items_is_not_a_retry(self):
        self.assertEqual(js("""
function f(forms){ for (let index = 0; index < forms.length; index++) { try { const d = parse(forms[index]); if (d) return d; } catch (e) { log(e); } } }
function g(q){ while (q.length) { try { return run(q.pop()); } catch (e) { log(e); } } }
"""), [])

    def test_attempt_counting_loops_are_retries(self):
        self.assertEqual(js("""
async function a(){ for (let attempt = 0; attempt < max; attempt++) { try { return await call(); } catch (e) { } } }
async function b(){ let tries = 0; while (tries < 5) { tries++; try { return await call(); } catch (e) { } } }
"""), ["RTY001", "RTY001"])

    def test_strings_and_comments_do_not_count(self):
        self.assertEqual(js("""
// while(true){ try { return 1; } catch(e){} }
const s = "while(true){ try { return 1 } catch(e){} }";
"""), [])


if __name__ == "__main__":
    unittest.main()
