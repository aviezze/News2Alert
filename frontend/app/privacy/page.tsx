import Link from "next/link";

const PARTS: [string, string[]][] = [
  ["What is kept", ["Your email, your watchlist and your alerts. If you choose a password, also a scrambled form of it that cannot be turned back. If you connect Telegram, also the number of that chat and your first name there.", "An address that nobody has shown to be theirs is deleted after 30 days.", "One cookie keeps you signed in for 30 days. There are no advertising or tracking cookies."]],
  ["Where it is kept", ["For news2alert.onrender.com, in a database at Supabase. The site itself runs on a server of Render. For 7 days its log shows which internet address and browser opened which page, and when.", "A copy that somebody runs on a computer of their own keeps everything on that computer."]],
  ["What it is used for", ["Signing you in and sending you the alerts you asked for. Nothing is sold or given to anyone."]],
  ["Who else is involved", ["If you ask a question about a share, Google’s Gemini gets the question and the stored headlines, but not who you are. Google may use questions to improve its products, so write nothing private.", "Telegram carries the messages if you connect it. The prices and charts on the Market page and on share pages come from TradingView, which sees your internet address when you open them. If you use Google to sign in, Google knows that you did and tells this site your email address. Nothing else from Google is kept."]],
  ["Leaving", ["Delete my account, on the Account page, removes all of this at once. Only the log stays until its 7 days are over, and for up to a day a scrambled mark that counts the questions you asked."]],
  ["Where things come from", ["Headlines belong to their publishers, and each one links to the original. Posts come from Bluesky and are erased here after 24 hours. News is read by Google’s Gemini. Posts are judged by Twitter-RoBERTa from Cardiff NLP, used under CC BY 4.0, and by FinBERT from Prosus AI."]],
];

export default function Page() {
  return (
    <div className="wrap mt-4">
      <p className="mb-6"><Link href="/" className="text-soft underline underline-offset-4 hover:text-ink">Back to News2Alert</Link></p>
      <h1 className="text-3xl font-semibold">Privacy</h1>
      <div className="mt-6 max-w-[68ch] space-y-8">
        {PARTS.map(([title, texts]) => <section key={title}><h2 className="text-2xl font-semibold">{title}</h2>{texts.map((t) => <p key={t} className="mt-2">{t}</p>)}</section>)}
      </div>
    </div>
  );
}
