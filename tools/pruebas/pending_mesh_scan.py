#!/usr/bin/env python3
"""Compile the actual pending-mesh scan in isolation (no graphics SDK required).
Run from any directory: python3 tools/pruebas/pending_mesh_scan.py
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'main/io/ProjectMeshes.cpp').read_text()
start = source.index('        // Snapshot solo para este barrido:')
end = source.index('        for (size_t i = 0; i < shared.size(); i++) PublishPending(shared[i]);', start)
scan = source[start:end] + '\n        return shared;\n'
harness = r'''
#include <vector>
#include <set>
#include <cassert>
#include <cstdio>
#include <ctime>
#include <algorithm>
struct MeshResource;
struct Mesh { MeshResource* mesh; };
struct MeshResource { std::vector<Mesh*> users; };
static std::vector<MeshResource*> reg, lib;
static std::vector<Mesh*> gPending;
static const std::vector<MeshResource*>& W3dMeshesRegistry() { return reg; }
static const std::vector<MeshResource*>& W3dMeshesLib() { return lib; }
static bool CanDefer(const Mesh* m) {
    const MeshResource* r = m ? m->mesh : NULL;
    return r && r->users.size() == 1 && r->users[0] == m;
}
static bool UserLive(const Mesh* m) {
    if (!m) return false;
    for (size_t i = 0; i < reg.size(); i++)
        for (size_t k = 0; k < reg[i]->users.size(); k++) if (reg[i]->users[k] == m) return true;
    for (size_t i = 0; i < lib.size(); i++)
        for (size_t k = 0; k < lib[i]->users.size(); k++) if (lib[i]->users[k] == m) return true;
    return false;
}
static std::vector<Mesh*> before() {
    std::vector<Mesh*> shared;
    for (size_t i = 0; i < gPending.size(); ) {
        if (!UserLive(gPending[i])) { gPending.erase(gPending.begin() + (long)i); continue; }
        if (!CanDefer(gPending[i])) shared.push_back(gPending[i]);
        i++;
    }
    return shared;
}
static std::vector<Mesh*> after() {
SCAN
}
static unsigned seed = 12345;
static unsigned next() { seed = seed * 1664525u + 1013904223u; return seed; }
static void check(const std::vector<Mesh*>& input) {
    gPending = input;
    const std::vector<Mesh*> expectedShared = before(), expectedPending = gPending;
    gPending = input;
    assert(after() == expectedShared);
    assert(gPending == expectedPending);
}
int main() {
    std::vector<Mesh> meshes(512);
    std::vector<MeshResource> resources(64);
    std::vector<Mesh*> input;
    check(input);
    for (int trial = 0; trial < 2000; trial++) {
        reg.clear(); lib.clear(); input.clear();
        for (size_t i = 0; i < resources.size(); i++) {
            resources[i].users.clear();
            (next() & 8 ? reg : lib).push_back(&resources[i]);
        }
        for (size_t i = 0; i < meshes.size(); i++) {
            meshes[i].mesh = &resources[next() % resources.size()];
            if (next() % 3) meshes[i].mesh->users.push_back(&meshes[i]);
            // Unregistered pointers must never be dereferenced by the scan.
            else meshes[i].mesh = NULL;
            if (next() % 2) input.push_back(&meshes[i]);
        }
        input.push_back(NULL);
        input.push_back(input[0]); // duplicates, including null
        check(input);
        input.resize(1); check(input);
    }
    reg.clear(); lib.clear();
    resources.resize(10000); meshes.resize(10000); input.clear();
    for (size_t i = 0; i < meshes.size(); i++) {
        resources[i].users.clear(); resources[i].users.push_back(&meshes[i]);
        meshes[i].mesh = &resources[i]; reg.push_back(&resources[i]);
        input.push_back(&meshes[i]);
    }
    for (size_t n = 100; n <= 10000; n *= 10) {
        reg.resize(n); input.resize(n);
        for (size_t i = 0; i < n; i++) { reg[i] = &resources[i]; input[i] = &meshes[i]; }
        check(input);
        const int repeats = n == 10000 ? 10 : 100;
        double elapsed[2];
        for (int version = 0; version < 2; version++) {
            clock_t t = clock();
            for (int r = 0; r < repeats; r++) {
                gPending = input;
                std::vector<Mesh*> shared = version ? after() : before();
                assert(shared.empty() && gPending.size() == n);
            }
            elapsed[version] = 1000.0 * (clock() - t) / CLOCKS_PER_SEC / repeats;
        }
        std::printf("P=R=U=%lu: before %.4f ms, after %.4f ms (scan only)\n",
                    (unsigned long)n, elapsed[0], elapsed[1]);
    }
    std::puts("PASS: 2000 deterministic equivalence fixtures plus scale cases");
}
'''.replace('SCAN', scan)
with tempfile.TemporaryDirectory(prefix='w3d-pending-') as temp:
    cpp, exe = Path(temp) / 'test.cpp', Path(temp) / 'test'
    cpp.write_text(harness)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++03', '-O2',
                    '-Wall', '-Wextra', '-Werror', str(cpp), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
