#!/usr/bin/env python3
"""Compile the real Timeline selection functions with a small model and compare to the old scans."""
import pathlib
import subprocess
import tempfile

root = pathlib.Path(__file__).resolve().parents[2]
source = (root / 'main/ui/ViewPorts/Timeline.cpp').read_text()
start = source.index('int DopeCurvesPicked(')
end = source.index('// ---- EDITAR LA SELECCION', start)
actual = source[start:end]

harness = r'''
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <random>
#include <set>
#include <string>
#include <vector>
struct AnimProperty { struct Keys : std::vector<int> { int Frame(size_t i) const { return (*this)[i]; } } keyframes; };
struct Timeline { struct DopeRow { int ownerKey, propId, compId; std::string name; }; std::vector<DopeRow> dopeRows; };
Timeline timeline, *g_tlActive = &timeline;
std::vector<AnimProperty> props;
std::set<std::string> g_dopeKeySel;
bool DopeVertexAnimOf(int owner) { return owner < 0; }
AnimProperty* DopeResolveProp(int, int prop, int, bool) { return prop >= 0 && prop < (int)props.size() ? &props[prop] : NULL; }
std::string DopeKeyId(int owner, int prop, int comp, int frame) {
    return std::to_string(owner) + "/" + std::to_string(prop) + "/" + std::to_string(comp) + "/" + std::to_string(frame);
}
''' + actual + r'''
int oldCurves(std::vector<AnimProperty*>& curves, std::vector<std::string>* names, bool edit) {
    curves.clear(); if (names) names->clear();
    if (!g_tlActive || g_dopeKeySel.empty()) return 0;
    for (const auto& d : g_tlActive->dopeRows) {
        if (d.propId < 0 || DopeVertexAnimOf(d.ownerKey)) continue;
        AnimProperty* ap = DopeResolveProp(d.ownerKey, d.propId, d.compId, edit); if (!ap) continue;
        bool sel = false;
        for (size_t i = 0; i < ap->keyframes.size() && !sel; ++i)
            sel = g_dopeKeySel.count(DopeKeyId(d.ownerKey, d.propId, d.compId, ap->keyframes.Frame(i))) > 0;
        if (!sel || std::find(curves.begin(), curves.end(), ap) != curves.end()) continue;
        curves.push_back(ap); if (names) names->push_back(d.name);
    }
    return (int)curves.size();
}
int oldKeys(std::vector<AnimProperty*>& curves, std::vector<int>& idx, bool edit) {
    curves.clear(); idx.clear(); std::vector<AnimProperty*> cs; oldCurves(cs, NULL, edit);
    if (cs.empty()) return 0;
    for (const auto& d : g_tlActive->dopeRows) {
        if (d.propId < 0 || DopeVertexAnimOf(d.ownerKey)) continue;
        AnimProperty* ap = DopeResolveProp(d.ownerKey, d.propId, d.compId, edit); if (!ap) continue;
        if (std::find(cs.begin(), cs.end(), ap) == cs.end()) continue;
        bool already = false; for (size_t q = 0; q < curves.size() && !already; ++q) already = curves[q] == ap;
        if (already) continue;
        for (size_t i = 0; i < ap->keyframes.size(); ++i)
            if (g_dopeKeySel.count(DopeKeyId(d.ownerKey, d.propId, d.compId, ap->keyframes.Frame(i)))) { curves.push_back(ap); idx.push_back((int)i); }
    }
    return (int)idx.size();
}
void check() {
    for (int edit = 0; edit < 2; ++edit) {
        std::vector<AnimProperty*> a(1, NULL), b(2, NULL); std::vector<std::string> an(1, "stale"), bn;
        int na = DopeCurvesPicked(a, &an, edit), nb = oldCurves(b, &bn, edit);
        assert(na == nb && a == b && an == bn);
        assert(DopeCurvesPicked(a, NULL, edit) == oldCurves(b, NULL, edit) && a == b);
        std::vector<int> ai(1, -1), bi;
        na = DopeKeysPicked(a, ai, edit); nb = oldKeys(b, bi, edit);
        assert(na == nb && a == b && ai == bi);
    }
}
int main(int argc, char**) {
    check(); g_tlActive = NULL; check(); g_tlActive = &timeline;
    // A duplicate curve's first row can have no selected keys; a later row must still win.
    props.assign(1, AnimProperty()); props[0].keyframes.push_back(1); props[0].keyframes.push_back(1); props[0].keyframes.push_back(2);
    timeline.dopeRows = {{1, 0, 0, "unselected"}, {2, 0, 0, "first selected"}, {3, 0, 0, "later"}};
    g_dopeKeySel.insert(DopeKeyId(2, 0, 0, 1)); g_dopeKeySel.insert(DopeKeyId(3, 0, 0, 2));
    check();
    std::vector<AnimProperty*> c; std::vector<std::string> names; std::vector<int> ix;
    assert(DopeCurvesPicked(c, &names, false) == 1 && names[0] == "first selected");
    assert(DopeKeysPicked(c, ix, false) == 2 && ix[0] == 0 && ix[1] == 1);
    std::mt19937 rng(1234);
    for (int trial = 0; trial < 2000; ++trial) {
        props.assign(rng() % 30, AnimProperty()); timeline.dopeRows.clear(); g_dopeKeySel.clear();
        for (auto& p : props) for (int i = 0, n = rng() % 8; i < n; ++i) p.keyframes.push_back(rng() % 5);
        for (int i = 0, n = rng() % 90; i < n; ++i) {
            Timeline::DopeRow d = { (int)(rng()%7)-1, (int)(rng()%(props.size()+3))-1, (int)(rng()%3), std::to_string(i) };
            timeline.dopeRows.push_back(d);
            for (int f = 0; f < 5; ++f) if (rng()%5 == 0) g_dopeKeySel.insert(DopeKeyId(d.ownerKey,d.propId,d.compId,f));
        }
        check();
    }
    puts("2000 randomized equivalence cases, empty/null and both edit modes: PASS");
    if (argc > 1) {
      for (int n : {400, 4000}) {
        props.assign(n, AnimProperty()); timeline.dopeRows.clear(); g_dopeKeySel.clear();
        for (int i = 0; i < n; ++i) {
            props[i].keyframes.push_back(1);
            Timeline::DopeRow d = { 1, i, 0, "row" }; timeline.dopeRows.push_back(d);
            g_dopeKeySel.insert(DopeKeyId(1,i,0,1));
        }
        for (int which = 0; which < 2; ++which) {
            auto t = std::chrono::steady_clock::now();
            for (int i = 0; i < 5; ++i) { if (which) DopeKeysPicked(c, ix, false); else oldKeys(c, ix, false); }
            auto us = std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-t).count();
            printf("%s: n=%d, 5 calls: %lld us, output=%zu\n", which ? "actual" : "old", n, (long long)us, ix.size());
        }
      }
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    cpp = pathlib.Path(tmp) / 'test.cpp'
    exe = pathlib.Path(tmp) / 'test'
    cpp.write_text(harness)
    subprocess.run(['g++', '-std=c++17', '-O2', '-Wall', '-Wextra', str(cpp), '-o', str(exe)], check=True)
    import sys
    subprocess.run([str(exe)] + sys.argv[1:], check=True)
