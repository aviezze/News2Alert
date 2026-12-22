/** The owner can look at the site as other people see it. The server reads this cookie and then answers the owner as it answers anyone else. */
function look(asOthers: boolean, path: string) {
  document.cookie = `news2alert-as-others=1; path=/; samesite=lax${asOthers ? "" : "; max-age=0"}`;
  location.assign(path);
}

export const AsOthers = () => (
  <button type="button" className="control mt-3 !bg-raised !text-ink" onClick={() => look(true, "/")}>See it as others do</button>
);

export const AsOthersBar = () => (
  <p className="wrap flex flex-wrap items-center gap-x-4 bg-raised">
    This is what other people see.
    <button type="button" className="control !px-0 !text-ink underline underline-offset-4" onClick={() => look(false, "/account")}>Back to my view</button>
  </p>
);
