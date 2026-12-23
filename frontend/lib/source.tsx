"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, friendlyError } from "./api";
import type { DocumentMeta, DocumentResponse, Fact, FactsResponse } from "./types";

/**
 * Click-to-source state for one patient workspace.
 * Documents are cached after the first fetch, so later clicks into the same note render at once.
 * Every chip click still calls /evidence/{id} in the background so the audit log records what was viewed.
 * `version` changes after uploads, deletions or transcript edits: caches and facts are reloaded.
 */
interface SourceState {
  open: boolean; // drawer visibility on narrow screens
  loading: boolean;
  error: string | null;
  doc: DocumentResponse | null;
  active: string | null; // evidence id the user clicked
  related: string[]; // other evidence ids cited by the same statement
  nonce: number; // bumps on every open, to re-trigger scroll + flash
  view: "text" | "original";
}

interface SourceApi extends SourceState {
  patientId: string;
  documents: DocumentMeta[];
  refYear: string;
  facts: FactsResponse | null;
  factsError: string | null;
  factsByEvidence: Map<string, Fact[]>;
  extraFacts: Map<string, Fact[]>;
  docOf: (eid: string) => DocumentMeta | undefined;
  openEvidence: (eid: string, related?: string[]) => void;
  openDocument: (docId: string, view?: "text" | "original") => void;
  selectSpan: (eid: string) => void;
  setView: (v: "text" | "original") => void;
  close: () => void;
}

const Ctx = createContext<SourceApi | null>(null);

const EMPTY: SourceState = {
  open: false,
  loading: false,
  error: null,
  doc: null,
  active: null,
  related: [],
  nonce: 0,
  view: "text",
};

export function SourceProvider({
  patientId,
  documents,
  refYear,
  version,
  children,
}: {
  patientId: string;
  documents: DocumentMeta[];
  refYear: string;
  version: number;
  children: React.ReactNode;
}) {
  const [state, setState] = useState<SourceState>(EMPTY);
  const [facts, setFacts] = useState<FactsResponse | null>(null);
  const [factsError, setFactsError] = useState<string | null>(null);
  const [extraFacts, setExtraFacts] = useState<Map<string, Fact[]>>(new Map());

  const docs = useRef(new Map<string, DocumentResponse>());
  const evToDoc = useRef(new Map<string, string>());
  const reqId = useRef(0);

  useEffect(() => {
    docs.current = new Map();
    evToDoc.current = new Map();
    setExtraFacts(new Map());
    setState((s) => (version === 0 ? EMPTY : { ...EMPTY, nonce: s.nonce }));
    let cancelled = false;
    setFactsError(null);
    api
      .facts(patientId)
      .then((f) => !cancelled && setFacts(f))
      .catch((e) => !cancelled && setFactsError(friendlyError(e)));
    return () => {
      cancelled = true;
    };
  }, [patientId, version]);

  const factsByEvidence = useMemo(() => {
    const m = new Map<string, Fact[]>();
    for (const f of facts?.facts ?? []) {
      for (const e of f.evidence_ids ?? []) {
        const list = m.get(e);
        if (list) list.push(f);
        else m.set(e, [f]);
      }
    }
    return m;
  }, [facts]);

  // evidence id -> doc id, known from the facts list before any document is opened
  const factDoc = useMemo(() => {
    const m = new Map<string, string>();
    for (const f of [...(facts?.facts ?? []), ...(facts?.rejected ?? [])])
      for (const e of f.evidence_ids ?? []) if (f.doc_id) m.set(e, f.doc_id);
    return m;
  }, [facts]);

  const docsById = useMemo(() => new Map(documents.map((d) => [d.doc_id, d])), [documents]);

  const docOf = useCallback(
    (eid: string) => {
      const id = evToDoc.current.get(eid) ?? factDoc.get(eid);
      return id ? docsById.get(id) : undefined;
    },
    [factDoc, docsById],
  );

  const remember = useCallback((d: DocumentResponse) => {
    docs.current.set(d.document.doc_id, d);
    for (const e of d.evidence) evToDoc.current.set(e.evidence_id, d.document.doc_id);
  }, []);

  const fetchDoc = useCallback(
    async (docId: string) => {
      const hit = docs.current.get(docId);
      if (hit) return hit;
      const d = await api.document(patientId, docId);
      remember(d);
      return d;
    },
    [patientId, remember],
  );

  const openEvidence = useCallback(
    (eid: string, related: string[] = []) => {
      const id = ++reqId.current;
      const rel = related.filter((r) => r !== eid);
      const knownDoc = evToDoc.current.get(eid);
      const cached = knownDoc ? docs.current.get(knownDoc) : undefined;
      setState((s) => ({
        ...s,
        open: true,
        error: null,
        active: eid,
        related: rel,
        loading: !cached,
        doc: cached ?? s.doc,
        nonce: s.nonce + 1,
        view: "text",
      }));
      // Always call the evidence endpoint: it is the audited "view_source" record and returns the facts.
      const evReq = api.evidence(patientId, eid).then((r) => {
        setExtraFacts((m) => {
          if (m.has(eid)) return m;
          const n = new Map(m);
          n.set(eid, r.facts);
          return n;
        });
        return r;
      });
      if (cached) {
        evReq.catch(() => undefined);
        return;
      }
      // Fetch the document in parallel when the facts list already says where this span lives.
      const guess = factDoc.get(eid);
      const docReq = guess ? fetchDoc(guess).catch(() => null) : null;
      evReq
        .then(async (r) => {
          const d = docReq ? await docReq : null;
          return d && d.document.doc_id === r.evidence.doc_id ? d : fetchDoc(r.evidence.doc_id);
        })
        .then((d) => {
          if (id !== reqId.current) return;
          setState((s) => ({ ...s, loading: false, doc: d, nonce: s.nonce + 1 }));
        })
        .catch((e) => {
          if (id !== reqId.current) return;
          setState((s) => ({ ...s, loading: false, error: friendlyError(e) }));
        });
    },
    [patientId, fetchDoc, factDoc],
  );

  const openDocument = useCallback(
    (docId: string, view: "text" | "original" = "text") => {
      const id = ++reqId.current;
      const cached = docs.current.get(docId);
      setState((s) => ({
        ...s,
        open: true,
        error: null,
        active: null,
        related: [],
        loading: !cached,
        doc: cached ?? s.doc,
        nonce: s.nonce + 1,
        view,
      }));
      if (cached) return;
      fetchDoc(docId)
        .then((d) => {
          if (id !== reqId.current) return;
          setState((s) => ({ ...s, loading: false, doc: d, nonce: s.nonce + 1 }));
        })
        .catch((e) => {
          if (id !== reqId.current) return;
          setState((s) => ({ ...s, loading: false, error: friendlyError(e) }));
        });
    },
    [fetchDoc],
  );

  const selectSpan = useCallback((eid: string) => {
    setState((s) => ({ ...s, active: eid, related: [] }));
  }, []);

  const setView = useCallback((v: "text" | "original") => setState((s) => ({ ...s, view: v, nonce: s.nonce + 1 })), []);
  const close = useCallback(() => setState((s) => ({ ...s, open: false })), []);

  const value = useMemo<SourceApi>(
    () => ({
      ...state,
      patientId,
      documents,
      refYear,
      facts,
      factsError,
      factsByEvidence,
      extraFacts,
      docOf,
      openEvidence,
      openDocument,
      selectSpan,
      setView,
      close,
    }),
    [state, patientId, documents, refYear, facts, factsError, factsByEvidence, extraFacts, docOf, openEvidence, openDocument, selectSpan, setView, close],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSource(): SourceApi {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useSource must be used inside SourceProvider");
  return ctx;
}

/** Facts extracted from one evidence span (facts endpoint first, evidence endpoint as fallback). */
export function factsForEvidence(src: SourceApi, eid: string): Fact[] | undefined {
  return src.factsByEvidence.get(eid) ?? src.extraFacts.get(eid) ?? (src.facts ? [] : undefined);
}
