// Refreshes src/r1docs/data/support_manifest.json.
//
// Unitree's page-list API only answers real browsers, so this runs in yours:
//   1. Open https://support.unitree.com/home/en/R1_developer
//   2. Open the developer console (F12 -> Console), paste this file, press Enter.
//   3. A file named support_manifest.json is downloaded. Replace
//      src/r1docs/data/support_manifest.json with it and open a pull request.
//
// It makes 2 requests per doc space (English + Chinese), the same ones the
// site makes when you open that space, spaced 0.5 s apart.
(async () => {
  const SPACES = [
    "R1_developer", "R1-A_developer", "R1-A-D_SDK_Development_Guide",
    "Teleoperation", "rl_gym", "dex3-1_hand", "dex1-1_gripper",
    "Dex5-1 SDK Development Guide", "navigation",
  ];
  const flat = (d, par = -1, o = []) => {
    for (const n of d) { const i = o.length; o.push({ n, par }); flat(n.children || [], i, o); }
    return o;
  };
  const tree = async (space, locale) => {
    const r = await fetch("https://robot-api.unitree.com/doc?space=" + encodeURIComponent(space) + "&locale=" + locale);
    const j = await r.json();
    await new Promise((res) => setTimeout(res, 500));
    return flat(j.data.directory);
  };
  const spaces = [];
  for (const space of SPACES) {
    const en = await tree(space, "en"), zh = await tree(space, "zh");
    const zhById = Object.fromEntries(zh.map((x) => [(x.n.url || "").split("/")[4], x.n]));
    const group = +en[0].n.url.split("/")[3];
    spaces.push({ space, group, pages: en.map((x) => {
      const id = +(x.n.url || "").split("/")[4], z = zhById[id] || {};
      return [id, x.n.path, x.par, x.n.name, z.name || "",
              (x.n.updateTime || "").slice(0, 10), (z.updateTime || "").slice(0, 10)];
    }) });
    console.log(space, en.length, "pages");
  }
  const lines = ["{", ` "generated": "${new Date().toISOString().slice(0, 10)}",`,
    ' "about": "Page list of the R1-related spaces on support.unitree.com. Used when the page-tree API refuses automated access. Each page: [id, path, parent index (-1 = top level), name_en, name_zh, updated_en, updated_zh]. Page text is fetched from https://doc-cdn.unitree.com/<group>/<id>/<locale>/<group>_<id>_<locale>. Refresh: see CONTRIBUTING.md.",',
    ' "spaces": ['];
  spaces.forEach((s, si) => {
    lines.push(`  {"space": ${JSON.stringify(s.space)}, "group": ${s.group}, "pages": [`);
    s.pages.forEach((p, pi) => lines.push("   " + JSON.stringify(p) + (pi < s.pages.length - 1 ? "," : "")));
    lines.push("  ]}" + (si < spaces.length - 1 ? "," : ""));
  });
  lines.push(" ]", "}");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "application/json" }));
  a.download = "support_manifest.json";
  a.click();
})();
