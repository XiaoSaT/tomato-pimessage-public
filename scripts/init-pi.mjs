import fs from "node:fs";
import {configDir,privateConfigPath,secureDir} from "../dist/packages/pi-extension/src/config.js";

const dir = configDir();
const file = privateConfigPath(dir);
try {
  secureDir(dir);
  // Do not overwrite either an existing legacy config or the current local file.
  fs.writeFileSync(file, fs.readFileSync(new URL("../config/pimessage.example.json", import.meta.url)), {flag:"wx", mode:0o600});
  console.log("Created disabled local configuration:", file);
} catch (error) {
  if (error.code !== "EEXIST") throw error;
  console.log("Existing configuration was not changed:", file);
}
