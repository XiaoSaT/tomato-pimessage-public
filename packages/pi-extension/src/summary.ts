export function summary(text: string, max=200): string {
 const clean=text
  .replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g,"")
  .replace(/\x1b\[[0-?]*[ -/]*[@-~]/g,"")
  .replace(/```[\s\S]*?(?:```|$)/g," [代码已省略] ")
  .replace(/~~~[\s\S]*?(?:~~~|$)/g," [代码已省略] ")
  .replace(/\[([^\]]+)\]\([^)]*\)/g,"$1")
  .replace(/https?:\/\/[^\s<>)]+/gi,"[链接]")
  .replace(/(?:Bearer\s+)[A-Za-z0-9._~+\/-]+=*/gi,"Bearer [已隐藏]")
  .replace(/\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+)/g,"[已隐藏]")
  .replace(/((?:password|passwd|secret|token|api[_-]?key|密码)\s*[:=：]\s*)(?:"[^"]*"|'[^']*'|[^\s，。;；]+)/gi,"$1[已隐藏]")
  .replace(/`?(?:[a-z]:[\\/]|\\\\)[^\r\n`，。；;]+?`(?=\s|$|[，。])/gi,"[路径]")
  .replace(/(?:[a-z]:[\\/]|\\\\)[^\s`，。；;]+/gi,"[路径]")
  .replace(/\/(?:home|Users|mnt|opt|etc|var|tmp|root|data)\/[^\s`，。；;]+/g,"[路径]")
  .replace(/[\x00-\x08\x0b-\x1f\x7f]/g,"")
  .replace(/[`*_#]/g,"").replace(/\s+/g," ").trim();
 return Array.from(clean).slice(0,Math.max(0,Math.min(500,max))).join("");
}
