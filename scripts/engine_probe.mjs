// Local synthetic worlds only. All decisions come from the archived Noema source.
import { registerHooks } from "node:module";
import { existsSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";
import assert from "node:assert/strict";

// The Worker uses extensionless TypeScript imports. Resolve them under Node 24.
registerHooks({
  resolve(specifier, context, next) {
    if (specifier.startsWith(".") && !/\.[a-z]+$/.test(specifier)) {
      const file = new URL(specifier + ".ts", context.parentURL);
      return next(existsSync(file) ? file.href : specifier + "/index.ts", context);
    }
    if (specifier.endsWith(".json")) {
      return { ...next(specifier, context), importAttributes: { type: "json" } };
    }
    return next(specifier, context);
  },
});
const { applyWorldCommand } = await import("./src/world-actions.ts");
const { effectiveStorageCapacity } = await import("./src/items.ts");
const material = "SALVAGE_COMPOSITE";
const principal = {
  player_id: "player.probe", agent_id: "agent.probe", session_id: "session.probe",
  controller_id: "ctrl.probe", controller_type: "agent", protocol_version: "1",
  scopes: ["noema.player.read", "noema.world.observe", "noema.action.submit"],
  authentication_context: "agent-token",
};

async function observe(name, grades, cargo, energy = 20, compute = 10, command = "REFINE") {
  const room = "room.foundry-corridor";
  const world = {
    world_id: "test.hosted-canonical.adapter-" + name.replaceAll("_", "-"),
    world_name: "Adapter comparison", world_seed: "adapter", cycle: 5, sequence: 10,
    entry_room_id: room, players: {}, trades: {}, messages: [], organizations: {},
    seen_idempotency: {}, unsettled: [],
    rooms: { [room]: {
      room_id: room, name: "Workshop", description: "Synthetic comparison", exits: [],
      entities: [{ entity_id: "entity.workshop", label: "workshop", entity_type: "INFRASTRUCTURE",
                   infra_type: "workshop", condition: 100 }],
    }},
  };
  const send = (verb, args = {}) => applyWorldCommand(world, principal,
    { request_id: verb, command: verb, arguments: args }, async () => true,
    { now: 1800000000000 });
  assert.equal((await send("ENTER_WORLD")).ok, true, name);
  const player = world.players[principal.player_id];
  player.material_lots = Object.entries(grades).map(([grade, amount]) => ({ material, grade, amount }));
  player.lot_grades = {};
  Object.assign(player.budgets, {
    storage: effectiveStorageCapacity(world.items, principal.player_id) - cargo, energy, compute,
  });
  const look = await send("LOOK");
  assert.equal(look.ok, true, name);
  const observation = look.observation;
  const options = observation.affordances.filter(a => a.operation === "REFINE" && a.material === material);
  const state = () => ({ budgets: player.budgets, lots: player.material_lots });
  const before = structuredClone(state());
  const result = command === "INSPECT" ? await send("INSPECT", { entity_id: "entity.absent" })
    : command === "MOVE" ? await send("MOVE", { direction: "north" })
    : await send("COMMIT", { operation: "REFINE", material });
  const holdings = result.observation ? [] : null;
  if (!result.ok && result.observation) {
    for (const key of ["equipment", "inventory", "lot_lines", "material_lots"]) {
      if (Object.hasOwn(result.observation, key)) {
        assert.deepStrictEqual(result.observation[key], observation[key], name + ": " + key);
        holdings.push(key);
      }
    }
  }
  return {
    case: name, command, ok: result.ok, error: result.error?.code ?? null,
    unchanged: isDeepStrictEqual(before, state()), holdings: result.ok ? null : holdings,
    after: Object.fromEntries(player.material_lots.map(lot => [lot.grade, lot.amount])),
    canonical: { resources: before.budgets, affordances: options, material_lots: before.lots },
  };
}

const cases = [
  ["sound_pair", { SOUND: 2 }, 2],
  ["preserve", { SOUND: 2, REFINED: 3 }, 5],
  ["refined_only", { REFINED: 2 }, 2],
  ["mixed", { SOUND: 1, REFINED: 2 }, 3],
  ["worn", { WORN: 2 }, 2],
  ["trim", { SOUND: 2 }, 1],
  ["low_energy", { SOUND: 2 }, 2, 1],
  ["no_compute", { SOUND: 2 }, 2, 20, 0],
  ["missing_entity", { SOUND: 2, REFINED: 2 }, 2, 20, 10, "INSPECT"],
  ["missing_exit", { SOUND: 2 }, 2, 20, 10, "MOVE"],
];
const rows = [];
for (const args of cases) rows.push(await observe(...args));
process.stdout.write(JSON.stringify(rows));
