"use strict";
const fs = require("node:fs");
const router = require("../static/core/router.js");
const groups = require("../static/core/route_groups.js");

const { booths, config, strategy, locks, selected, editor } = JSON.parse(fs.readFileSync(0, "utf8"));
const reports = [];
const reorder = strategy ? groups.generator(strategy, locks, new Set(selected), reports) : null;
const route = router.planRoute(booths, {
  config, mode: "custom", keepCompleted: editor, strictMesh: !!strategy, reorder,
});
process.stdout.write(JSON.stringify({ route, reports }));
