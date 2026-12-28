import { Check, Copy } from "lucide-react";
import { type ComponentProps, isValidElement, memo, useEffect, useRef, useState } from "react";
import ReactMarkdown, { type Components, type Options } from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";
import { normalizeMath } from "../math";

/** Divide il testo in blocchi, senza spezzare il codice. */
function blocks(text: string): string[] {
  const result: string[] = [];
  let code = false;
  let current = "";
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) code = !code;
    if (line === "" && !code) {
      if (current) result.push(current);
      current = "";
    } else current += (current ? "\n" : "") + line;
  }
  if (current) result.push(current);
  return result;
}

/** Blocco di codice con linguaggio e pulsante Copia. */
function Code({ children }: ComponentProps<"pre">) {
  const pre = useRef<HTMLPreElement>(null);
  const [result, setResult] = useState<"" | "Copiato" | "Copia non riuscita">("");
  useEffect(() => {
    if (!result) return;
    const timer = setTimeout(() => setResult(""), 2000);
    return () => clearTimeout(timer);
  }, [result]);
  const copy = () => navigator.clipboard.writeText(pre.current!.textContent!.replace(/\n$/, ""))
    .then(() => setResult("Copiato"), () => setResult("Copia non riuscita"));
  const className = isValidElement<{ className?: string }>(children) ? children.props.className : "";
  return (
    <div className="code">
      <header>
        <span>{className?.match(/language-(\S+)/)?.[1] ?? "codice"}</span>
        <button onClick={copy}>
          {result === "Copiato" ? <Check size={14} /> : <Copy size={14} />}
          <span aria-live="polite">{result || "Copia"}</span></button>
      </header>
      <pre ref={pre}>{children}</pre>
    </div>
  );
}

const COMPONENTS: Components = { pre: ({ children }) => <Code>{children}</Code> };

const REMARK: Options["remarkPlugins"] = [remarkGfm, [remarkMath, { singleDollarTextMath: false }]];
// una formula ancora incompleta resta grigia, non rossa
const REHYPE: Options["rehypePlugins"] = [[rehypeKatex, { errorColor: "#9a9ea5", strict: false }]];

const Block = memo(({ text }: { text: string }) => (
  <ReactMarkdown remarkPlugins={REMARK} rehypePlugins={REHYPE} components={COMPONENTS}>{normalizeMath(text)}</ReactMarkdown>
));

/** Durante lo streaming si ridisegna solo l'ultimo blocco. */
export const Markdown = memo(({ text }: { text: string }) => (
  <div className="markdown">{blocks(text).map((block, i) => <Block key={i} text={block} />)}</div>
));
