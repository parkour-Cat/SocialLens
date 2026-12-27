import type { LinkProblem } from "../shared/messages";
import catalog from "../../../skills/catalog.json";

export type Example = keyof typeof catalog;
export const examples = Object.keys(catalog) as Example[];
export const isExample = (intent: Intent): intent is Example => Object.hasOwn(catalog, intent);
export const exampleText = (intent: Example, lang: "zh" | "en") => catalog[intent][lang];

export type Intent = "install" | "start" | "upgrade" | "extension" | "repair" | "configure" | Example;
export type Client = "auto" | "codex" | "claude" | "openclaw" | "other";
export type Connection = {
  connected: boolean; backendVersion: string | null; problem: LinkProblem | null; seen: boolean; port: number | null;
};
const validVersion = /^\d{1,6}\.\d{1,6}\.\d{1,6}$/;
const repo = "https://github.com/parkour-Cat/SocialLens";
export const releasePage = (version: string) => `${repo}/releases/tag/v${version}`;

export function classify(state: Connection, version: string): Intent {
  if (!state.connected) {
    if (state.problem !== "offline") return "repair";
    return state.seen ? "start" : "install";
  }
  const peer = state.backendVersion;
  if (!peer || !validVersion.test(peer)) return "repair";
  const diff = peer.split(".").map((part, index) => Number(part) - Number(version.split(".")[index])).find(n => n !== 0);
  if (diff) return diff > 0 ? "extension" : "upgrade";
  return state.problem ? "repair" : "example";
}

function wheel(version: string) {
  if (!validVersion.test(version)) throw new Error("Invalid extension version");
  return `${repo}/releases/download/v${version}/sociallens-${version}-py3-none-any.whl`;
}
function portFlag(port: number | null) {
  return Number.isInteger(port) && port && port > 0 && port <= 65535 && port !== 17800 ? ` --port ${port}` : "";
}
export function manualSteps(version: string, port: number | null) {
  return `uv tool install --python 3.12 "${wheel(version)}"\nsociallens agent start${portFlag(port)}`;
}

const issues: Record<LinkProblem, [string, string]> = {
  address: ["地址格式有误", "Invalid address"],
  custom: ["使用自定义连接", "Custom connection"],
  auth: ["连接被拒绝", "Connection denied"],
  unexpected: ["端口响应异常", "Unexpected response on this port"],
  timeout: ["本机服务响应超时", "Server timed out"],
  unlinked: ["服务已启动，插件未连上", "Server up, extension not connected"],
  missing_actions: ["插件缺少部分功能", "Extension missing actions"],
  offline: ["暂未检测到本机服务", "No local service detected"],
  worker: ["插件暂时无法响应", "Extension is not responding"],
};
export function issueText(problem: LinkProblem | null, lang: "zh" | "en") {
  return problem ? issues[problem][lang === "zh" ? 0 : 1] : "";
}

// Fixed templates only. Browser tab titles, site content, account state, tokens,
// unvalidated server responses and WebSocket close reasons never enter this text.
export function makePrompt(intent: Intent, client: Client, state: Connection, version: string, lang: "zh" | "en", demo = false) {
  const Z = (zh: string, en: string) => lang === "zh" ? zh : en;
  if (!validVersion.test(version)) throw new Error("Invalid extension version");
  if (isExample(intent)) {
    const { name } = catalog[intent];
    const task = exampleText(intent, lang);
    if (!demo) return task.prompt;
    const tool = `get_skill_example(skill="${name}", language="${lang}")`;
    const cli = `sociallens skill demo ${name} --lang ${lang}`;
    return Z(
      `请用 SocialLens 的 ${name} 技能演示。只用 ${tool} 返回的内置虚构样本。若工具未接入，可在本机运行 ${cli} 获取同一份样本。两者都不可用就停止并说明。不要访问网站、启动服务或读取我的真实资料。请标明“虚构示例”。\n${task.demo}`,
      `Demonstrate the SocialLens ${name} skill. Use only the synthetic example from ${tool}. If unavailable, try ${cli} locally for the same sample. If neither works, stop and explain. Do not visit sites, start services or read my real data. Label this as a synthetic example.\n${task.demo}`);
  }
  const ext = `SocialLens v${version}`;
  const peer = state.backendVersion && validVersion.test(state.backendVersion) ? `v${state.backendVersion}` : "";
  const specific = (["codex", "claude", "openclaw", "other"] as const).find(id => id === client);
  const flag = portFlag(state.port);
  const clientFlag = specific || "CLIENT";
  const run = `sociallens agent setup --client ${clientFlag}${flag}`;
  const check = specific === "other" ? `sociallens agent check${flag}` : `sociallens agent check --client ${clientFlag}${flag}`;
  const intro = Z(`我已安装 ${ext} 浏览器插件。`, `My ${ext} browser extension is installed.`);
  const safety = Z("仅在浏览器所在电脑、当前用户权限下操作。保留已有配置和数据，不读取或输出密码、Cookie、令牌，不关闭其他程序。需要登录、授权或修改系统启动项时先问我。",
    "Work on the browser's computer as the current user. Preserve existing data and settings. Do not access or expose passwords, cookies or tokens or stop unrelated programs. Ask me before sign-in, elevated permissions or changing OS startup settings.");
  const location = state.port && (flag || state.port === 17800)
    ? `http://127.0.0.1:${state.port}` : Z("自定义连接，请先向我确认目标，勿另起默认服务。", "Custom connection. Confirm the target with me before starting a service.");
  const task = Z(`插件状态为「${issueText(state.problem, lang) || "已连接"}」。`, `Extension state is “${issueText(state.problem, lang) || "connected"}”.`);
  const steps = [intro, `${task} ${location} ${peer}`.trim(), safety];
  const guide = `${repo}/blob/v${version}/INSTALL_AGENT.md`;
  const verify = Z(`用 ${check} 检查连接。实际调用 status、list_platforms 和 get_skill_example()，核对五项内置任务和客户端实际加载的技能。区分已通过、待重启和未验证。只汇报摘要，不采集平台内容。`,
    `Run ${check}. Test status, list_platforms and get_skill_example() to verify the connection and five bundled tasks. Check which skills the client has loaded. Distinguish passed, restart needed and unverified. Summarize only, without fetching platform content.`);
  if (state.port == null) {
    steps.push(Z("请先核对插件的高级设置与原有服务地址，确认目标前不要执行安装、配置或启动命令。不要让我发送含凭据的地址。",
      "Check the extension's advanced settings and original service address. Wait for target confirmation before installing, configuring or launching. Do not ask me to share credentials."));
    return steps.join("\n");
  }
  if (!specific) steps.push(Z("先确认自己能在本机运行命令。把 CLIENT 替换为当前 Agent 对应的 codex、claude、openclaw 或 other。", "Check that you can run local commands. Replace CLIENT with codex, claude, openclaw or other for this Agent."));
  if (intent === "extension") {
    steps.push(Z("后台版本较新。保留后台，指导我从原安装来源更新插件，在浏览器中确认刷新。不要降级服务。", "The backend is newer. Keep it and guide me through updating and reloading the extension from the original source. Do not downgrade the server."));
  } else if (intent === "repair") {
    steps.push(Z("请诊断本机 SocialLens。先核对服务状态、端口占用、插件版本和连接权限。若服务已在运行，先重连插件。不要重复安装或覆盖同名配置。仅修复已确认的问题。", "Diagnose SocialLens. Check service state, port ownership, versions and connection permissions. Reconnect first if the server is running. Avoid reinstalling or overwriting existing entries. Repair confirmed issues only."));
  } else if (intent === "start") {
    steps.push(Z(`请复用已有安装。如已配置同端口工具，先调用 status 唤起服务。若仍未启动，检查端口和版本，运行 sociallens agent start${flag}。未找到安装时先告知我。`,
      `Reuse my installation. Try status on the configured port to wake the service. If stopped, check the port and version, then run sociallens agent start${flag}. Tell me if the installation is missing.`));
  } else {
    if (intent !== "configure") {
      steps.push(Z(`请${intent === "upgrade" ? "升级" : "配置"}本机服务。先检查已有安装并复用同版，禁止降级。优先使用我提供的同版本本地安装包或本项目 backend/dist/v${version} 或 backend/dist 中的同版文件，核对 SHA256SUMS-${version}.txt。否则只从官方同版发布获取并校验 GitHub SHA-256。找不到匹配版本就停下说明。`,
        `${intent === "upgrade" ? "Upgrade" : "Set up"} the local server. Inspect existing installations and reuse the same version. No downgrade. Prefer my supplied matching wheel or this project's backend/dist/v${version} or backend/dist and verify SHA256SUMS-${version}.txt. Otherwise use only the matching official release and verify its GitHub SHA-256. Stop if unavailable.`));
      const folder = `sociallens-local-v${version}`;
      steps.push(Z(`本地试用包可在当前目录或用户下载目录 Downloads 的 ${folder} 文件夹或同名 zip 中找到，请只查找这些指定文件。若未发布且没找到，询问我的解压位置。`,
        `Check only the current directory and Downloads for the ${folder} folder or matching zip. If unpublished and missing, ask where I extracted it.`));
      steps.push(wheel(version), Z("用 uv tool install --python 3.12 安装已校验的本地 wheel。缺少 uv 时用官方用户级安装方式。升级前确认旧服务没有运行中的任务，按原启动方式停止它，保留原有可选依赖。", "Install the verified local wheel with uv tool install --python 3.12. Use official user-level uv setup if needed. Before upgrading, check for active tasks and stop the old service via its launcher. Retain optional dependencies."));
    }
    steps.push(Z(`仅为当前 Agent 配置 MCP 和技能。运行 ${run}，根据结果处理缺失项。保留我修改过的技能和同名配置，报告冲突项。`,
      `Configure MCP and skills for the current Agent only. Run ${run} and resolve any missing steps. Preserve my edited skills and existing entries. Report any conflicts.`));
  }
  steps.push(verify, Z(`如需参考，查看同版本本地指南 INSTALL_AGENT.md 或 ${guide}。`, `If needed, consult the matching local INSTALL_AGENT.md or ${guide}.`));
  return steps.join("\n");
}
