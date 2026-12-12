// 发布前把合成引擎和模型从 ../app 拷进 vendor/，这样装到别处的包里不需要整个仓库。
// 在仓库里开发时不用跑：lib/voice.js 找不到 vendor/ 就直接用 ../app 下的那份。
import {cpSync, mkdirSync, rmSync} from "node:fs";
import {dirname, join} from "node:path";
import {fileURLToPath} from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
rmSync(join(root, "vendor"), {recursive: true, force: true});
mkdirSync(join(root, "vendor"), {recursive: true});
cpSync(join(root, "..", "app", "src", "engine"), join(root, "vendor", "engine"), {recursive: true});
cpSync(join(root, "..", "app", "public", "models"), join(root, "vendor", "models"), {recursive: true});
console.log("vendor/engine、vendor/models 拷好了");
