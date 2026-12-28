/** Codice da lasciare com'è: blocchi recintati (anche ancora aperti) e codice in linea. */
const CODE = /(^[ \t]*```[\s\S]*?(?:^[ \t]*```|$(?![\s\S]))|`+[^`]*`+)/m;

/**
 * I modelli scrivono le formule in quattro modi: $..$, $$..$$, \(..\) e \[..\].
 * Qui diventano tutte $$..$$: in linea, oppure su righe proprie se occupano la riga intera.
 */
export function normalizeMath(text: string): string {
  return text.split(CODE).map((part, i) => (i % 2 ? part : convert(part))).join("");
}

function convert(text: string): string {
  return text
    .replace(/^([ \t]*)(?:\\\[([\s\S]+?)\\\]|\$\$([^$]+?)\$\$)[ \t]*$/gm, (_, indent, a, b) =>
      [`${indent}$$`, `${indent}${(a ?? b).trim()}`, `${indent}$$`].join("\n"))
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, formula) => inline(`\\displaystyle ${formula.trim()}`))
    .replace(/\\\((.+?)\\\)/g, (_, formula) => inline(formula.trim()))
    // "$5 e $10" sono prezzi: una formula non ha spazi accanto ai $ né una lettera o una cifra subito dopo
    .replace(/(?<![\\$\w])\$(?![\s$])([^$\n]*[^\s$\\]|[^\s$\\])\$(?![\w$])/g, (_, formula) => inline(formula));
}

const inline = (formula: string) => "$$" + formula + "$$";
