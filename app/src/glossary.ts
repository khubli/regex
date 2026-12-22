// Abbreviations a developer meets in entries, defined in Regex's own words. On a change page the first use of each
// becomes a button that opens its definition (the popover attribute: no script needed). Add a term here when an
// entry uses one a reader from another product would not know; leave out the ones as common as KYC, UPI or PAN.
import { esc } from "./html.ts";

export type Term = { term: string; full: string; note: string; also?: string[] };

export const GLOSSARY: Term[] = [
  { term: "AFA", full: "Additional factor of authentication", note: "A second check, such as an OTP or PIN, on top of the card or account details." },
  { term: "AMC", full: "Asset management company", note: "The firm that runs a mutual fund's schemes." },
  { term: "AePS", full: "Aadhaar Enabled Payment System", note: "Basic banking at an agent's device, authenticated by Aadhaar number and fingerprint." },
  { term: "BBPS", full: "Bharat Bill Payment System", note: "The network that lets any app or agent pay bills to any biller on it." },
  { term: "CERSAI", full: "Central Registry of Securitisation Asset Reconstruction and Security Interest of India", note: "The body that runs the Central KYC Records Registry." },
  { term: "CKYCRR", full: "Central KYC Records Registry", note: "The national store of customers' KYC records, shared by banks, insurers and securities firms and run by CERSAI. A CKYC ID points to one customer's record.", also: ["CKYC"] },
  { term: "CTR", full: "Cash transaction report", note: "A monthly report to FIU-IND of cash dealings above ten lakh rupees, including smaller linked ones that add up to it.", also: ["CTRs"] },
  { term: "DC1", full: "Dispute settlement cycles", note: "DC1 and DC2 are UPI's settlement cycles for disputes (refunds, chargebacks and adjustments), kept apart from the cycles for ordinary payments.", also: ["DC2"] },
  { term: "DIGIPIN", full: "Digital postal index number", note: "India Post's 10-character code for a small square of land, used as a precise address." },
  { term: "DMA", full: "Direct marketing agent", note: "An agent a bank engages to market its products, often by phone or online." },
  { term: "DP", full: "Depository participant", note: "An agent of a depository (NSDL or CDSL) that opens and keeps investors' demat accounts." },
  { term: "DSA", full: "Direct selling agent", note: "An agent a bank engages to find customers and sell its products." },
  { term: "FATCA", full: "Foreign Account Tax Compliance Act", note: "A US law; with the OECD's CRS (Common Reporting Standard) it makes financial firms collect tax residency and report foreign tax residents' accounts.", also: ["CRS"] },
  { term: "FATF", full: "Financial Action Task Force", note: "The intergovernmental body that sets anti-money-laundering standards and lists countries whose controls fall short." },
  { term: "FIU-IND", full: "Financial Intelligence Unit - India", note: "The government body banks, brokers and other reporting entities send cash, suspicious and cross-border transaction reports to under the anti-money-laundering law." },
  { term: "IIBF", full: "Indian Institute of Banking and Finance", note: "The body that runs certification courses for bank staff and agents, such as the debt recovery agent certificate." },
  { term: "IRCS", full: "IMPS Real Time Clearing System", note: "NPCI's back office for IMPS, where members settle payments and raise, answer and adjust disputes." },
  { term: "KRA", full: "KYC Registration Agency", note: "A SEBI-registered agency that keeps investors' KYC records, so a broker, fund or depository participant can reuse KYC done by another." },
  { term: "LCR", full: "Liquidity coverage ratio", note: "A bank's high-quality liquid assets against its net cash outflows over 30 days of stress; it must stay at or above 100%." },
  { term: "MCC", full: "Merchant category code", note: "A four-digit code that says what kind of business a merchant runs." },
  { term: "MII", full: "Market infrastructure institution", note: "A stock exchange, clearing corporation or depository." },
  { term: "MPOR", full: "Margin period of risk", note: "The days a clearing corporation assumes it needs to close out a defaulting member's positions; margins cover price moves over that time." },
  { term: "NACH", full: "National Automated Clearing House", note: "NPCI's system for bulk and recurring debits and credits, such as loan instalments, mandates and salaries." },
  { term: "NBFC", full: "Non-banking financial company", note: "A lender or financial firm regulated by RBI that is not a bank and cannot take demand deposits." },
  { term: "NTSL", full: "Net settlement report", note: "NPCI's report to each member of what it owes or is owed in a settlement cycle, line by line." },
  { term: "OCI", full: "Overseas Citizen of India", note: "A foreign citizen of Indian origin registered as an OCI cardholder." },
  { term: "OVD", full: "Officially valid document", note: "An identity or address document the KYC rules accept, such as a passport, driving licence, voter ID or proof of Aadhaar." },
  { term: "PEP", full: "Politically exposed person", note: "Someone who holds or held a prominent public function, or their family or close associates; KYC rules ask for extra checks." },
  { term: "PMLA", full: "Prevention of Money-laundering Act, 2002", note: "India's anti-money-laundering law. Its rules say who a customer is checked as, what records are kept and what is reported to FIU-IND.", also: ["PML"] },
  { term: "PPI", full: "Prepaid payment instrument", note: "A wallet or prepaid card that holds money loaded in advance." },
  { term: "PROI", full: "Person resident outside India", note: "Someone not resident in India under foreign exchange law, such as a non-resident Indian or a foreign national." },
  { term: "PSP", full: "Payment service provider", note: "In UPI, the bank that connects an app or merchant to UPI." },
  { term: "RE", full: "Regulated entity", note: "A bank or other firm that the regulator supervises and the rules apply to." },
  { term: "STR", full: "Suspicious transaction report", note: "A report to FIU-IND of a transaction, or an attempt at one, that gives grounds to suspect crime, whatever its amount.", also: ["STRs"] },
  { term: "TCC", full: "Transaction credit confirmation", note: "The beneficiary bank's message that it credited a payment that had timed out and was treated as approved." },
  { term: "UMRN", full: "Unique Mandate Reference Number", note: "The number NACH gives a mandate, used to present debits on it, change it or cancel it." },
  { term: "TPAP", full: "Third-party application provider", note: "A UPI app run by a company that is not a bank; it reaches UPI through a PSP bank." },
  { term: "TRAI", full: "Telecom Regulatory Authority of India", note: "The telecom regulator; its rules govern telemarketing calls and messages." },
  { term: "UCC", full: "Unique client code", note: "The code a broker gives each client and reports to the exchange with every order." },
  { term: "UDIR", full: "Unified Dispute and Issue Resolution", note: "UPI's interfaces that let an app raise and track a customer's complaint from inside the app." },
  { term: "URCS", full: "NPCI's dispute system for UPI", note: "Where UPI members raise, answer and settle disputes such as chargebacks, refunds and adjustments." },
  { term: "VIPV", full: "Video in-person verification", note: "KYC done over a live video call with the client instead of meeting them." },
  { term: "VPA", full: "Virtual payment address", note: "A UPI ID, such as name@bank." },
];

const BY_WORD = new Map<string, Term>(GLOSSARY.flatMap((t) => [t.term, ...(t.also ?? [])].map((w) => [w, t] as const)));
const WORDS = new RegExp(`(?<![\\w@/.-])(${[...BY_WORD.keys()].sort((a, b) => b.length - a.length).join("|")})(s?)(?![\\w@-])`, "g");
const id = (t: Term) => `term-${t.term.toLowerCase()}`;

/**
 * Marks the first use of each term in a piece of HTML as a button that opens its definition.
 * `seen` carries the terms already marked on the page; their definitions are rendered once by termNotes.
 * Text inside links and existing buttons is left alone.
 */
export function defineTerms(htmlText: string, seen: Set<Term>): string {
  let skip = 0;
  return htmlText.split(/(<[^>]+>)/).map((part) => {
    if (part.startsWith("<")) {
      if (/^<(a|button)[\s>]/i.test(part)) skip++;
      else if (/^<\/(a|button)>/i.test(part)) skip = Math.max(0, skip - 1);
      return part;
    }
    if (skip) return part;
    return part.replace(WORDS, (m, word: string) => {
      const t = BY_WORD.get(word)!;
      if (seen.has(t)) return m;
      seen.add(t);
      return `<button type="button" class="term" popovertarget="${id(t)}" title="${esc(t.full)}">${m}</button>`;
    });
  }).join("");
}

/** The definitions of the terms marked on a page, as popovers. */
export function termNotes(seen: Set<Term>): string {
  return [...seen].map((t) => `<div class="term-note" id="${id(t)}" popover><p><strong>${esc(t.term)}${
    t.also?.length ? `, ${esc(t.also.join(", "))}` : ""}</strong> · ${esc(t.full)}</p><p>${esc(t.note)}</p></div>`).join("");
}
