import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Shared markdown config: no images, links open in a new tab. */
export default function Md({ text }: { text: string }) {
  return <Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]} components={{ a: ({ node, ...p }) => <a {...p} target="_blank" rel="noreferrer" /> }}>{text}</Markdown>;
}
