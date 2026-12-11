# Live WhatsApp Cloud API Setup Guide (Meta + Vercel)

Vapsi works out of the box in **Simulator mode** (`WhatsApp: Simulator mode`) with zero Meta credentials. Follow these 4 steps to switch to **Live WhatsApp** (`WhatsApp: Live`) so real customer WhatsApp messages create Bedrock Action Cards in DynamoDB and owner-approved replies send back via WhatsApp Cloud API.

---

## Step 1: Create a Meta WhatsApp App & Get Credentials
1. Go to **https://developers.facebook.com/apps** → **Create App** → choose **Other** → **Business** (or **WhatsApp** use case).
2. In the left sidebar, add the **WhatsApp** product and open **WhatsApp → API Setup**.
3. Copy these two values:
   - **Temporary / System User Access Token** → this is your `WHATSAPP_ACCESS_TOKEN`.
   - **Phone number ID** (under the test *"From"* number) → this is your `WHATSAPP_PHONE_NUMBER_ID`.
4. Under **To**, add and verify your own personal WhatsApp number as a test recipient (required by Meta in Sandbox/Development mode).
5. Pick any random secret string you invent (e.g., `vapsi_verify_2026_secret`) → this is your `WHATSAPP_VERIFY_TOKEN`.

---

## Step 2: Add Environment Variables in Vercel (or Local `.env`)
In **Vercel Dashboard → Project (`vapsi-karobar`) → Settings → Environment Variables**, add these 3 variables (mark the token as encrypted/sensitive; never hardcode or commit to Git):

| Environment Variable | Value |
| :--- | :--- |
| `WHATSAPP_VERIFY_TOKEN` | Your chosen verify string (e.g. `vapsi_verify_2026_secret`) |
| `WHATSAPP_ACCESS_TOKEN` | Meta Graph API Bearer token from **API Setup** |
| `WHATSAPP_PHONE_NUMBER_ID` | Numeric Phone Number ID from **API Setup** |

After adding them in Vercel, **Redeploy** so the serverless function picks up the new variables. The header pill will automatically switch from **`WhatsApp: Simulator mode`** to **`● WhatsApp: Live`**.

*(For local testing, paste the same 3 values into your local gitignored `.env` file.)*

---

## Step 3: Configure the Webhook in Meta Developer Dashboard
1. In your Meta App sidebar, open **WhatsApp → Configuration** (under **Webhook**).
2. Click **Edit** and enter:
   - **Callback URL:**
     ```text
     https://vapsi-karobar.vercel.app/api/whatsapp/webhook
     ```
   - **Verify token:** *(the exact same string you set in `WHATSAPP_VERIFY_TOKEN`)*
3. Click **Verify and save**. Meta sends a `GET` request with `hub.mode=subscribe`, `hub.verify_token`, and `hub.challenge` — Vapsi validates the token and echoes `hub.challenge` with HTTP `200`.
4. Immediately below **Webhook fields**, click **Manage** and toggle **Subscribe** ON for **`messages`**.

---

## Step 4: Live End-to-End Test
1. From your verified personal WhatsApp number, send a Roman Urdu message to Meta's test number:
   > `bhai 1 vitamin c serum bhej dein f-10 islamabad, cod ho jayegi?`
2. Open **https://vapsi-karobar.vercel.app/commerce** — within **3 seconds**, a new Action Card appears with a green **`● Live WhatsApp`** badge.
3. Review or edit the Roman Urdu draft and click **`✓ Approve & Send via Live WhatsApp`**.
4. Your phone receives the real WhatsApp reply via `POST https://graph.facebook.com/v23.0/{WHATSAPP_PHONE_NUMBER_ID}/messages`, inventory decrements in DynamoDB, and the KPIs + COD Dispatch sheet update automatically.

> **Human-in-the-Loop Safety (Rule 3):** Vapsi **never** auto-replies to inbound WhatsApp messages. A reply is only sent when the store owner explicitly clicks **Approve**. If Meta returns an API error (e.g., expired token or unverified test recipient), the error is shown clearly on the card and the card is **not** marked sent.
