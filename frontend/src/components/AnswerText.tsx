import { Fragment } from "react";

type Props = { text: string; active?: string | null; onCite?: (id: string) => void };

const CITATION = /\[([^\]]+)\]/g;

function renderLine(line: string, key: string, active: string | null | undefined, onCite?: (id: string) => void) {
  const out: React.ReactNode[] = [];
  let last = 0;
  for (const match of line.matchAll(CITATION)) {
    const start = match.index ?? 0;
    out.push(line.slice(last, start));
    const ids = match[1].split(",").map((s) => s.trim());
    out.push(
      <span key={`${key}-${start}`} className="cites">
        {ids.map((id) => (
          <button
            key={id}
            type="button"
            className={`cite${active === id ? " cite--active" : ""}${id.startsWith("ledger:") ? " cite--ledger" : ""}${id.startsWith("driver:") ? " cite--driver" : ""}`}
            onClick={() => onCite?.(id)}
            title={`Show source ${id}`}
          >
            {id}
          </button>
        ))}
      </span>,
    );
    last = start + match[0].length;
  }
  out.push(line.slice(last));
  return out;
}

export function AnswerText({ text, active, onCite }: Props) {
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="answer-text">
      {blocks.map((block, bi) => {
        const lines = block.split("\n");
        const items = lines.filter((l) => l.startsWith("- "));
        const lead = lines.filter((l) => !l.startsWith("- "));
        return (
          <Fragment key={bi}>
            {lead.length > 0 && <p>{renderLine(lead.join(" "), `p${bi}`, active, onCite)}</p>}
            {items.length > 0 && (
              <ul>
                {items.map((l, li) => (
                  <li key={li}>{renderLine(l.slice(2), `l${bi}-${li}`, active, onCite)}</li>
                ))}
              </ul>
            )}
          </Fragment>
        );
      })}
    </div>
  );
}
