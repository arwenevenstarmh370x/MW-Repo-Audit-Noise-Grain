// make_renders.jsx -- render Add Grain on a flat gray solid, for tools/check_render.py.
//
// In After Effects: Settings > Scripting & Expressions > "Allow Scripts to Write Files and Access Network", then
// File > Scripts > Run Script File... and choose this file. It asks for an output folder, then renders:
//   addgrain_seed0.mov            720x540, 24 fps, 48 frames, Add Grain default (Random Seed 0)
//   addgrain_seed7.mov            the same with Random Seed 7
//   addgrain_speed0p25.mov        the same with Animation Speed 0.25 and Animate Smoothly off, 160 frames (optional
//                                 check: each noise picture is held for 4 frames, and the pattern returns after 128)
// and writes make_renders_log.txt with the After Effects version and every value it set.
// Each comp holds one gray solid at the comp origin. Viewing Mode = Final Output. Output: "High Quality with Alpha"
// (Apple ProRes 4444). Then run:
//   python3 tools/check_render.py --seed0 <folder>/addgrain_seed0.mov --seed7 <folder>/addgrain_seed7.mov
// Not yet run in this form: its parts come from two scripts that ran on After Effects 2026 (26.5). The effect's
// match name is "VISINF Grain Implant" (Visual Infinity). Send a report if it fails on your version.

(function () {
    var folder = Folder.selectDialog("Choose a folder for the Add Grain renders");
    if (!folder) return;
    var OUT = folder.fsName + "/";
    var LOGFILE = OUT + "make_renders_log.txt";
    var GRAY = [0.5, 0.5, 0.5];
    var lines = [];

    function log(s) {                      // rewritten after every line, so an error keeps the log up to that line
        lines.push(s);
        try {
            var f = new File(LOGFILE);
            f.encoding = "UTF-8";
            f.lineFeed = "Unix";
            f.open("w");
            f.write(lines.join("\n") + "\n");
            f.close();
        } catch (e) {}
    }
    function findProp(group, name) {
        for (var i = 1; i <= group.numProperties; i++) {
            var p = group.property(i);
            if (p.name === name) return p;
            if (p.propertyType === PropertyType.INDEXED_GROUP || p.propertyType === PropertyType.NAMED_GROUP) {
                var r = findProp(p, name);
                if (r) return r;
            }
        }
        return null;
    }
    function setProp(fx, name, value) {
        var p = findProp(fx, name);
        if (!p) { log("    property not found: " + name); return; }
        try { p.setValue(value); log("    set " + name + " = " + value + " (now " + p.value + ")"); }
        catch (e) { log("    FAILED to set " + name + ": " + e.toString()); }
    }
    function logValues(fx) {
        var names = ["Viewing Mode", "Size", "Intensity", "Softness", "Animation Speed", "Animate Smoothly", "Random Seed"];
        var out = [];
        for (var k = 0; k < names.length; k++) {
            var p = findProp(fx, names[k]);
            out.push(names[k] + " " + (p ? p.value : "?"));
        }
        log("    values: " + out.join(", "));
    }

    var proj = app.newProject();
    var comps = [];
    function makeComp(name, frames, setup) {
        var fps = 24;
        var comp = proj.items.addComp(name, 720, 540, 1.0, frames / fps, fps);
        var solid = comp.layers.addSolid(GRAY, name + " solid", 720, 540, 1.0, frames / fps);
        log("comp " + name + ": 720x540, 24 fps, " + frames + " frames, gray solid at the comp origin");
        var fx = solid.property("ADBE Effect Parade").addProperty("VISINF Grain Implant");
        setProp(fx, "Viewing Mode", 3);    // popup values: 1 Preview, 2 Blending Matte, 3 Final Output
        if (setup) setup(fx);
        logValues(fx);
        comps.push(comp);
    }

    log("After Effects " + app.version + ", " + new Date().toString());
    makeComp("addgrain_seed0", 48, null);
    makeComp("addgrain_seed7", 48, function (fx) { setProp(fx, "Random Seed", 7); });
    makeComp("addgrain_speed0p25", 160, function (fx) {
        setProp(fx, "Animation Speed", 0.25);
        setProp(fx, "Animate Smoothly", 0);
    });

    var rq = proj.renderQueue;
    for (var c = 0; c < comps.length; c++) {
        var item = rq.items.add(comps[c]);
        var om = item.outputModule(1);
        try { om.applyTemplate("High Quality with Alpha"); }
        catch (e) { log("FAILED output template: " + e.toString() + "; templates: " + om.templates.join(" | ")); }
        om.file = new File(OUT + comps[c].name + ".mov");
        log("queued " + comps[c].name);
    }
    var t0 = new Date();
    try { rq.render(); } catch (e2) { log("render failed: " + e2.toString()); }
    log("render took " + Math.round((new Date().getTime() - t0.getTime()) / 1000) + " s");
    for (var r = 1; r <= rq.numItems; r++) {
        var st = rq.item(r).status;
        log("render item " + rq.item(r).comp.name + ": " + (st === RQItemStatus.DONE ? "DONE" : st.toString()));
    }
    alert("make_renders finished. Renders and log in " + OUT);
})();
