# Put News2Alert online

| | What runs | Address | Works while | You need |
|---|---|---|---|---|
| 1. Render, free | Everything for you. For others: news, alerts, Telegram, and prices from TradingView | Fixed | While someone has it open, and 15 minutes longer | Free accounts at GitHub, Render and Supabase, no card |
| 2. The free link from your computer | Everything | New at every start | Your computer is on | Nothing |
| 3. A server at Azure | Everything | Fixed | Always | A student account at Azure |
| 4. Your own address, from your computer | Everything | Fixed | Your computer is on | A domain and a free Cloudflare account |
| 5. Any other server | Everything | Fixed | Always | A domain and a server |

## 1. Render, free

The computer at home can be off. The account with your email sees everything. Other people sign up and see what visitors see.

1. **The project:** put this folder into a GitHub repository. Never add the file `.env` to it.
2. **The database:** at [Supabase](https://supabase.com/dashboard), make a new project on the free plan, in the region Mumbai or Singapore. Let it generate the database password and keep a copy. When it is ready, choose Connect, then Session pooler, and copy the address. Put the password where it says `[YOUR-DATABASE-PASSWORD]`, without the brackets.
3. **The site:** at [Render](https://dashboard.render.com), choose New, then Web Service, then your repository. Language: Docker. Region: Singapore. Instance type: **Free**. Add these environment variables, then deploy:

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | the address from Supabase |
   | `TELEGRAM_BOT_TOKEN` | the token from @BotFather |
   | `OWNER_EMAIL` | your Google email. Without it nobody sees prices or signals |
   | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | the two keys from the next section. Without them nobody can make an account |
   | `GEMINI_API_KEY` | a free key from [AI Studio](https://aistudio.google.com/apikey). Without it, word lists judge the news |

4. The first build takes 10 to 15 minutes. The address stands at the top of the page and ends in `.onrender.com`.
5. Open the address and continue with the Google account from `OWNER_EMAIL`. Then restart the site once: in Render choose Manual Deploy, then Restart service. From then on your account is the owner's.
6. **One bot, one copy:** stop the copy on your computer, or make a second bot for it with `/newbot`.
7. **It sleeps:** Render stops a free site 15 minutes after the last use, and then no alerts are sent. A page that is open in a browser counts as use, so keep one open while you want prices and alerts. The next visit wakes the site: the pages come back in about a minute, prices and signals within two or three.
   - A monitor such as [UptimeRobot](https://uptimerobot.com) that looks at the address every 5 minutes keeps it awake, and one site fits in the 750 hours a month that Render gives. Render does not forbid this, but [its staff wrote](https://community.render.com/t/will-using-cron-jobs-to-hit-free-tier-web-service-every-13-14-minutes-use-up-my-free-instance-hours/23630) that it goes against the spirit of the free plan. That is for you to decide.
   - Render's cheapest paid plan does not sleep.
8. **After a week without a visit** Supabase pauses the free database. Open the project there and choose Restore.

### Sign-in with Google

Google confirms that an address belongs to the person who types it. The keys are free and need no card.

1. Open the [Google Cloud console](https://console.cloud.google.com/auth/overview) and make a project. Any name works.
2. Under Google Auth Platform, choose Get started. App name: News2Alert. Support email and contact: your own. Audience: External.
3. Under Branding, enter your address as the home page, for example `https://news2alert.onrender.com`, and the same with `/privacy` behind it as the privacy policy. Add `news2alert.onrender.com` under Authorised domains. Leave the logo empty: with one, Google reviews the app first. Save.
4. Under Audience, choose Publish app.
5. Under Clients, choose Create client, then Web application. Under "Authorised redirect URIs" add your address with `/api/auth/google/back` behind it, for example `https://news2alert.onrender.com/api/auth/google/back`.
6. Copy the client ID and the client secret to Render. Never put them into the repository.

**Codes by email as well:** Render lets free sites send no ordinary email. With a free key from [Brevo](https://www.brevo.com) as `MAIL_KEY`, and the sender address you confirmed there as `MAIL_USER`, people without a Google account can sign up too. They get a code by email.

**A newer version:** put it into the same repository. Render builds it by itself, and accounts stay in Supabase.

**What free means here:** a tenth of a processor, so pages can take some seconds. Once a day the site studies ten years of prices again, which takes 10 to 15 minutes; until then it uses what it learned the day before. Prices are asked for every three to four minutes. Yahoo sometimes refuses for a few minutes; the site says so and tries again by itself. NSE sometimes refuses Render's servers, and then its filings are missing. The large tone models do not fit, so without a Gemini key word lists judge the news.

## 2. The free link from your computer

`start-news2alert.bat` prints it, and the Account page shows it. It is meant for trying things out: Cloudflare lets it carry 200 requests at a time.

## 3. A server at Azure

1. Open <https://signup.azure.com/studentverification?offerType=1>. Sign in with a personal Microsoft account, then enter your college email as the school email. This page needs no card. If you are asked for one, you are on Azure's ordinary sign-up: close it. If it says "You do not have access", only Microsoft's support can change that. Many students reported it in 2026. Use another way below.
2. Double-click `extras\put-online.bat`. It asks you to sign in to Azure, to agree to the cost, and for your Telegram bot's token. The rest takes about 20 minutes.
3. Your browser opens the site. Make your account there: the first account owns the site.

**What it costs:** about $25 a month in Central India and $30 to $60 elsewhere, taken from the $100 of student credit. That is about two to four months. When the credit is used up, Azure switches the server off. A student can renew the account once a year. The window shows the price for your server at the end.

**A newer version, or changed settings:** double-click `extras\put-online.bat` again. Accounts stay. Lines that you fill in in `.env`, such as `MAIL_USER`, go to the server with it.

**An address of your own:** at your domain's provider, add an A record that points to the server's number, which `extras\put-online.bat` shows. Write `SITE_DOMAIN=your-domain` in `.env` and run it again.

**To remove it:** in the [Azure portal](https://portal.azure.com), open Resource groups, news2alert, Delete. This deletes the accounts too, and stops the cost.

**If it does not work from your computer:** `python3 deploy/azure.py` does the same in Azure's own Cloud Shell, after you upload and unzip the project there.

## 4. Your own address, from your computer

1. Add your domain to a free [Cloudflare](https://dash.cloudflare.com) account and follow its steps until it says the domain is active.
2. In Cloudflare, open Zero Trust, then Networks, then Tunnels. Create a tunnel of the type Cloudflared.
3. It shows a command with a long token at the end. Copy only the token.
4. Add a public hostname: your domain, type `HTTP`, URL `web:3001`.
5. In the `.env` file of this folder, change or add these lines:

   ```
   COMPOSE_PROFILES=own-address
   TUNNEL_TOKEN=the long token
   SITE_ADDRESS=https://your-domain
   ```

6. Double-click `start-news2alert.bat`.

## 5. Any other server

You need Ubuntu 24.04 with 4 GB of memory and 20 GB of disk. Intel, AMD and ARM all work. Oracle Cloud had an Always Free server with 2 ARM cores and 12 GB when this was written. It asks for a card to check who you are, and it sometimes has no free place.

1. In the provider's settings, open the ports 80 and 443 to everyone, and 22 to yourself.
2. In your domain's settings, add an A record that points to the server's number (its IP address).
3. Copy the project there and start it:

   ```
   scp news2alert.zip ubuntu@SERVER-NUMBER:
   ssh ubuntu@SERVER-NUMBER
   sudo apt install -y unzip && unzip news2alert.zip -d news2alert && cd news2alert
   sudo bash deploy/server.sh
   ```

   It asks for the address and the bot's token. The https certificate comes by itself. At the end it shows a link: make your own account there, because the first account owns the site.

4. On your own computer, empty the line `TELEGRAM_BOT_TOKEN=` in `.env` and start again. One bot can serve only one copy.

**A newer version:** unzip it over the folder and run the last command again. Accounts stay.

## Good to know about a server

**Backups:** accounts, watchlists and Telegram connections are copied to `backups/` in the project folder there every night. On Azure that folder is `/opt/news2alert`. Copy that folder somewhere else now and then. To put one back, start a fresh copy, make no account, and run:

```
gunzip -c backups/2026-12-31.sql.gz | sudo docker compose exec -T db psql -U news2alert news2alert
```

**What the server can reach:** some sites refuse servers. The setup shows at the end which news sources and whether Yahoo answered. If Yahoo refuses, only your own price pages stay empty: visitors never see Yahoo's prices.

## Before you tell many people

- **Set up Google sign-in or email.** Without one of them nobody but you can make an account, because an address cannot be checked. For email, in `.env`, set `MAIL_USER` to a Gmail address and `MAIL_PASSWORD` to an [app password](https://myaccount.google.com/apppasswords).
- **Ask Business Standard.** Its terms do not say clearly whether another site may show its headlines, even with a link. Until you know, `VISITORS_HIDE=Business Standard` in `.env` keeps them for you alone. NSE filings, RBI, SEBI and public posts stay.
- **Keep prices and signals to yourself.** The site does this by itself. Showing NSE prices to the public needs a licence from NSE Data & Analytics, also for delayed and end-of-day prices. SEBI does not let people who only teach use the prices of the last 30 days to suggest what a named share will do. A live buy or sell signal does that, and a disclaimer does not change it. This is a reading of public pages, not legal advice.
- **The FinBERT model** states no licence for its weights. For a site that earns money, ask Prosus AI or use another model.
