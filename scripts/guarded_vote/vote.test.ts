import { it, expect } from "vitest";
import { createServer } from "node:http";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtempSync, realpathSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { harness } from "./agent-http-do-fixture";
import { mintControllerToken } from "../src/auth";

for (const scenario of ["partial", "closing", "late"]) {
  it(
    "reconciles one " + scenario + " vote through SDK and Worker",
    async () => {
      const h = harness();
      const a = (await h.agent()).access_token;
      const b = (
        await mintControllerToken(h.env, {
          handle: "Second",
          controllerType: "agent",
          playerId: "player.second",
        })
      ).access_token;
      for (const token of [a, b])
        expect((await (await h.command(token, "ENTER_WORLD")).json()).ok).toBe(
          true,
        );
      const world = (await h.persistedWorld())!;
      const id = "player.boundary";
      const p = world.players[id];
      p.budgets.energy = 60;
      p.budgets.storage -= 3;
      p.material_lots = [
        { material: "SALVAGE_COMPOSITE", grade: "SOUND", amount: 3 },
      ];
      await h.seedWorld(world);
      const observed = (await (await h.command(a, "OBSERVE")).json())
        .observation;
      expect(observed.cycle).toBe(0);
      if (scenario !== "partial") {
        if (scenario === "late") {
          const away = (await h.persistedWorld())!;
          away.players[id].last_seen_ms = Date.now() - 31 * 60_000;
          await h.seedWorld(away);
        }
        const advance = await (await h.command(b, "WAIT")).json();
        expect(advance.observation.cycle).toBe(Number(scenario === "late"));
      }
      const snapshot = async () => {
        const w = (await h.persistedWorld())!;
        const { budgets, material_lots, wait_until_cycle } = w.players[id];
        return {
          cycle: w.cycle,
          sequence: w.sequence,
          budgets,
          material_lots,
          wait_until_cycle,
        };
      };
      const before = await snapshot();
      let requests = 0;
      const sent: string[] = [];
      const results: string[] = [];
      let stop: () => void;
      const synthetic = randomBytes(24).toString("hex");
      const home = realpathSync(mkdtempSync(join(tmpdir(), "suite-vote-")));
      const server = createServer(async (req, res) => {
        requests++;
        if (
          req.method !== "POST" ||
          req.url !== "/v1/command" ||
          req.headers.authorization !== "Bearer " + synthetic
        ) {
          res.writeHead(403).end();
          return;
        }
        let raw = "";
        for await (const chunk of req) raw += chunk;
        const body = JSON.parse(raw);
        sent.push(JSON.stringify(body));
        const reply = await h.hit("/v1/command", body, a);
        const payload = await reply.text();
        results.push(payload);
        if (sent.length <= 2) {
          stop();
          res.destroy();
          return;
        }
        res
          .writeHead(reply.status, { "Content-Type": "application/json" })
          .end(payload);
      });
      await new Promise<void>((resolve, reject) =>
        server.once("error", reject).listen(0, "127.0.0.1", resolve),
      );
      const endpoint =
        "http://127.0.0.1:" + (server.address() as { port: number }).port;
      const invoke = (phase: string) =>
        new Promise<string>((resolve, reject) => {
          const c = spawn(process.env.PROBE_PY!, [process.env.PROBE_FILE!], {
            env: {
              PATH: process.env.PATH,
              HOME: home,
              PYTHONPATH:
                process.env[phase === "unsupported" ? "OLD_PATH" : "NEW_PATH"],
              NO_PROXY: "*",
            },
          });
          let output = "",
            err = "";
          c.stdout.on("data", (b) => (output += b));
          c.stderr.on("data", (b) => (err += b));
          let timedOut = false;
          const timer = setTimeout(() => {
            timedOut = true;
            c.kill("SIGKILL");
          }, 8000);
          stop = () => {
            c.kill("SIGKILL");
          };
          c.on("error", reject);
          c.on("close", (code, signal) => {
            clearTimeout(timer);
            if (
              !timedOut &&
              signal === "SIGKILL" &&
              ((phase === "start" && results.length === 1) ||
                (phase === "interrupt" && results.length === 2))
            )
              resolve("LOST");
            else if (code === 0) resolve(output.trim());
            else
              reject(
                new Error(
                  "controller " +
                    phase +
                    " exit " +
                    code +
                    " " +
                    signal +
                    " " +
                    err.slice(-350),
                ),
              );
          });
          c.stdin.end(
            JSON.stringify({
              phase,
              home,
              endpoint,
              observed,
              synthetic: phase === "other" ? "other-fixture" : synthetic,
            }),
          );
        });
      try {
        expect(await invoke("unsupported")).toBe("UNSUPPORTED");
        expect(sent).toHaveLength(0);
        expect(await invoke("start")).toBe("LOST");
        expect(JSON.parse(sent[0])).toMatchObject({
          command: "WAIT_IF_CURRENT",
          arguments: { expected_cycle: 0 },
        });
        const committed = await snapshot();
        const first = JSON.parse(results[0]);
        if (scenario === "late") {
          expect(first.error.code).toBe("STALE_HEAD");
          expect(committed).toEqual(before);
        } else {
          expect(first.ok).toBe(true);
          expect(committed.cycle).toBe(Number(scenario === "closing"));
          expect(committed.budgets.storage).toBe(before.budgets.storage + 1);
        }
        h.restart();
        expect(await invoke("other")).toBe("WAIT_OUTBOX_BLOCKED");
        expect(sent).toHaveLength(1);
        expect(await invoke("interrupt")).toBe("LOST");
        expect(await snapshot()).toEqual(committed);
        h.restart();
        expect(await invoke("rollback")).toBe("OPT_OUT_BLOCKED");
        expect(sent).toHaveLength(2);
        expect(await invoke("recover")).toBe(
          scenario === "late" ? "WAIT_OUTBOX_BLOCKED" : "WAIT_OUTBOX_RECOVERED",
        );
        expect(sent).toHaveLength(3);
        expect(requests).toBe(3);
        expect(new Set(sent).size).toBe(1);
        expect(results[2] === results[1] || scenario === "late").toBe(true);
        if (scenario !== "late") expect(results[1] === results[0]).toBe(true);
        else expect(JSON.parse(results[1]).error.code).toBe("STALE_HEAD");
        expect(await snapshot()).toEqual(committed);
      } finally {
        server.closeAllConnections();
        server.close();
        rmSync(home, { recursive: true, force: true });
      }
    },
    30000,
  );
}
