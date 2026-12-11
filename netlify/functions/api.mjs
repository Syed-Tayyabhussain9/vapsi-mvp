/**
 * Vapsi Netlify Functions API Adapter — AWSome Build Hackathon 1.0
 * Serves /api/* using Amazon Bedrock + Amazon DynamoDB (Table: VapsiEvents)
 * with resilient in-memory fallback.
 *
 * NOTE: Set VAPSI_AWS_ACCESS_KEY_ID, VAPSI_AWS_SECRET_ACCESS_KEY, VAPSI_AWS_REGION
 * in Netlify Environment Variables (avoids AWS Lambda reserved AWS_* names).
 */

import crypto from "node:crypto";
import { BedrockRuntimeClient, ConverseCommand } from "@aws-sdk/client-bedrock-runtime";
import { DynamoDBClient } from "@aws-sdk/client-dynamodb";
import { DynamoDBDocumentClient, ScanCommand, PutCommand, BatchWriteCommand } from "@aws-sdk/lib-dynamodb";

function getEnv(name, fallback = "") {
  try {
    if (typeof Netlify !== "undefined" && Netlify?.env?.get) {
      const val = Netlify.env.get(name);
      if (val) return val.trim();
    }
  } catch {
    // Fallback to process.env
  }
  return (process.env[name] || fallback).trim();
}

const STORE_PROFILE = {
  store_name: "GlowPK Naturals — Synthetic Demo Store",
  data_label: "SYNTHETIC DATA",
  currency: "PKR",
  supplier_name: "Lahore Botanicals Wholesale [SYNTHETIC]",
  supplier_phone: "+92-300-0000999",
};

const DEFAULT_GUARDRAILS = {
  max_discount_pct: 15,
  standard_shipping_pkr: 200,
  free_shipping_threshold_pkr: 3000,
  cod_risk_threshold: 2,
  low_stock_threshold: 6,
};

const INITIAL_CATALOG = [
  { sku: "SKU-01", name: "Vitamin C Brightening Serum", aliases: ["vitamin c", "vit c", "serum", "brightening serum", "وٹامن سی", "سیرم"], price_pkr: 2200, cogs_pkr: 750, stock: 18, replenishment_days: 30, upsell_sku: "SKU-02", upsell_bundle_price_pkr: 3400, upsell_offer: "Pair with Sunblock SPF 50 for Rs. 3,400 (Save Rs. 400 + Free COD)" },
  { sku: "SKU-02", name: "Sunblock SPF 50 Gel", aliases: ["sunblock", "sunscreen", "spf", "spf 50", "سن بلاک"], price_pkr: 1600, cogs_pkr: 520, stock: 24, replenishment_days: 30, upsell_sku: "SKU-02", upsell_bundle_price_pkr: 2900, upsell_offer: "Buy 2 for Rs. 2,900 (Save Rs. 300)" },
  { sku: "SKU-03", name: "Niacinamide Barrier Moisturizer", aliases: ["niacinamide", "moisturizer", "moisturiser", "barrier cream", "موئسچرائزر"], price_pkr: 1850, cogs_pkr: 600, stock: 15, replenishment_days: 35, upsell_sku: "SKU-05", upsell_bundle_price_pkr: 2750, upsell_offer: "Add Gentle Salicylic Cleanser for Rs. 2,750 total (Save Rs. 300)" },
  { sku: "SKU-04", name: "Rosemary Hair Growth Oil", aliases: ["rosemary", "hair oil", "oil", "hair growth", "تیل", "ہیر آئل"], price_pkr: 1950, cogs_pkr: 620, stock: 9, replenishment_days: 45, upsell_sku: "SKU-04", upsell_bundle_price_pkr: 3500, upsell_offer: "2-Bottle 90-Day Course for Rs. 3,500 (Save Rs. 400 + Free COD)" },
  { sku: "SKU-05", name: "Gentle Salicylic Cleanser", aliases: ["cleanser", "facewash", "face wash", "salicylic", "کلینزر"], price_pkr: 1200, cogs_pkr: 380, stock: 22, replenishment_days: 30, upsell_sku: "SKU-03", upsell_bundle_price_pkr: 2750, upsell_offer: "Complete Acne Duo with Niacinamide Moisturizer for Rs. 2,750 (Save Rs. 300)" },
  { sku: "SKU-06", name: "Under-Eye Peptide Roll-On", aliases: ["under eye", "eye roll", "peptide", "dark circles", "roll on"], price_pkr: 1450, cogs_pkr: 450, stock: 12, replenishment_days: 40, upsell_sku: "SKU-01", upsell_bundle_price_pkr: 3300, upsell_offer: "Add Vitamin C Serum for Rs. 3,300 (Save Rs. 350 + Free COD)" },
  { sku: "SKU-07", name: "Retinol 0.2% Night Treatment", aliases: ["retinol", "night treatment", "night serum", "anti aging"], price_pkr: 2400, cogs_pkr: 800, stock: 14, replenishment_days: 45, upsell_sku: "SKU-03", upsell_bundle_price_pkr: 3800, upsell_offer: "Add Niacinamide Barrier Moisturizer for Rs. 3,800 (Save Rs. 450 + Free COD)" },
  { sku: "SKU-08", name: "Hydrating Rose Mist & Toner", aliases: ["rose mist", "toner", "mist", "rose water", "ٹونر"], price_pkr: 950, cogs_pkr: 290, stock: 30, replenishment_days: 25, upsell_sku: "SKU-08", upsell_bundle_price_pkr: 750, upsell_offer: "Add-on to any order for Rs. 750 flat (Save Rs. 200)" },
];

const INITIAL_CUSTOMERS = [
  { customer_id: "CUST-01", name: "Ayesha Tariq", city: "Islamabad", phone: "+92-300-0000101", completed_orders: 2, rto_returns: 0, tier: "REPEAT", risk_profile: "LOW", last_purchased_sku: "SKU-01", days_since_last_order: 32, notes: "Reliable repeat buyer. Vitamin C Serum reorder cycle overdue (32/30 days).", synthetic_tag: "[SYNTHETIC DATA]" },
  { customer_id: "CUST-02", name: "Bilal Ahmed", city: "Lahore", phone: "+92-300-0000102", completed_orders: 1, rto_returns: 0, tier: "REPEAT", risk_profile: "LOW", last_purchased_sku: "SKU-04", days_since_last_order: 46, notes: "Overdue for 45-day Rosemary Hair Oil reorder.", synthetic_tag: "[SYNTHETIC DATA]" },
  { customer_id: "CUST-03", name: "Kamran Siddiqui", city: "Karachi", phone: "+92-300-0000103", completed_orders: 1, rto_returns: 3, tier: "HIGH_RISK", risk_profile: "HIGH", last_purchased_sku: "SKU-04", days_since_last_order: 14, notes: "3 prior COD Return-to-Origin refusals. Must phone-verify or take advance payment.", synthetic_tag: "[SYNTHETIC DATA]" },
  { customer_id: "CUST-04", name: "Zara Malik", city: "Rawalpindi", phone: "+92-300-0000104", completed_orders: 0, rto_returns: 0, tier: "NEW", risk_profile: "LOW", last_purchased_sku: null, days_since_last_order: null, notes: "New prospective buyer with zero prior orders.", synthetic_tag: "[SYNTHETIC DATA]" },
  { customer_id: "CUST-05", name: "Usman Ghani", city: "Peshawar", phone: "+92-300-0000105", completed_orders: 3, rto_returns: 0, tier: "VIP", risk_profile: "LOW", last_purchased_sku: "SKU-02", days_since_last_order: 29, notes: "VIP loyal buyer (3/3 successful COD deliveries). Eligible for loyalty bundle perks.", synthetic_tag: "[SYNTHETIC DATA]" },
  { customer_id: "CUST-06", name: "Hina Pervez", city: "Faisalabad", phone: "+92-300-0000106", completed_orders: 1, rto_returns: 1, tier: "STANDARD", risk_profile: "MEDIUM", last_purchased_sku: "SKU-03", days_since_last_order: 18, notes: "1 prior RTO return. Confirm full street address and landmark before shipping.", synthetic_tag: "[SYNTHETIC DATA]" },
];

function buildFreshState() {
  const now = new Date().toISOString();
  const chats = {};
  for (const c of INITIAL_CUSTOMERS) {
    chats[c.customer_id] = [
      {
        id: `welcome-${c.customer_id}`,
        sender: "system",
        text: `WhatsApp session ready for ${c.name} (${c.city}) • SYNTHETIC DEMO DATA`,
        timestamp: now,
        is_voice: false,
      },
    ];
  }
  return {
    store: structuredClone(STORE_PROFILE),
    guardrails: structuredClone(DEFAULT_GUARDRAILS),
    catalog: structuredClone(INITIAL_CATALOG),
    customers: structuredClone(INITIAL_CUSTOMERS),
    actions: [],
    chats,
    dispatch_orders: [],
    audit_log: [],
    metrics: {
      orders_processed: 0,
      cards_approved: 0,
      cards_held: 0,
      time_saved_minutes: 0,
      aov_lift_pkr: 0,
      retention_revenue_pkr: 0,
      rto_fees_saved_pkr: 0,
      simulated_day_offset: 0,
    },
  };
}

let memoryState = buildFreshState();

function getAwsRuntime() {
  const accessKeyId = getEnv("VAPSI_AWS_ACCESS_KEY_ID");
  const secretAccessKey = getEnv("VAPSI_AWS_SECRET_ACCESS_KEY");
  const region = getEnv("VAPSI_AWS_REGION", "ap-southeast-2");
  const tableName = getEnv("DYNAMODB_TABLE_NAME", "VapsiEvents");
  const modelId = getEnv("BEDROCK_MODEL_ID", "apac.amazon.nova-lite-v1:0");
  const hasKeys = Boolean(accessKeyId && secretAccessKey);

  if (!hasKeys) {
    return { hasKeys: false, region, tableName, modelId, ddb: null, bedrock: null };
  }

  const credentials = { accessKeyId, secretAccessKey };
  const ddbClient = new DynamoDBClient({ region, credentials });
  const ddb = DynamoDBDocumentClient.from(ddbClient, {
    marshallOptions: { removeUndefinedValues: true },
  });
  const bedrock = new BedrockRuntimeClient({ region, credentials });
  return { hasKeys: true, region, tableName, modelId, ddb, bedrock };
}

function stripNulls(obj) {
  if (Array.isArray(obj)) return obj.map(stripNulls);
  if (obj && typeof obj === "object") {
    const out = {};
    for (const [k, v] of Object.entries(obj)) {
      if (v !== undefined && v !== null) out[k] = stripNulls(v);
    }
    return out;
  }
  return obj;
}

async function ddbPut(rt, pk, sk, payload, status) {
  if (!rt.ddb) return false;
  try {
    await rt.ddb.send(new PutCommand({
      TableName: rt.tableName,
      Item: stripNulls({ pk, sk, ...payload }),
    }));
    status.storage_mode = "dynamodb";
    return true;
  } catch (err) {
    status.storage_mode = "local_fallback";
    status.last_aws_error = `DynamoDB write fallback: ${err.message}`;
    return false;
  }
}

async function batchWriteAll(rt, requests) {
  for (let i = 0; i < requests.length; i += 25) {
    const chunk = requests.slice(i, i + 25);
    await rt.ddb.send(new BatchWriteCommand({
      RequestItems: { [rt.tableName]: chunk },
    }));
  }
}

async function syncFullStateToDdb(rt, state, status) {
  if (!rt.ddb) return;
  try {
    const puts = [];
    for (const item of state.catalog) puts.push({ PutRequest: { Item: stripNulls({ pk: "CATALOG", sk: item.sku, ...item }) } });
    for (const c of state.customers) puts.push({ PutRequest: { Item: stripNulls({ pk: "CUSTOMER", sk: c.customer_id, ...c }) } });
    puts.push({ PutRequest: { Item: stripNulls({ pk: "CONFIG", sk: "GUARDRAILS", ...state.guardrails }) } });
    puts.push({ PutRequest: { Item: stripNulls({ pk: "METRICS", sk: "GLOBAL", ...state.metrics }) } });
    await batchWriteAll(rt, puts);
    status.storage_mode = "dynamodb";
  } catch (err) {
    status.storage_mode = "local_fallback";
    status.last_aws_error = `DynamoDB seed fallback: ${err.message}`;
  }
}

async function loadState(rt, status) {
  if (!rt.ddb) return memoryState;
  try {
    const res = await rt.ddb.send(new ScanCommand({ TableName: rt.tableName }));
    const items = res.Items || [];
    if (!items.length) {
      const fresh = buildFreshState();
      await syncFullStateToDdb(rt, fresh, status);
      memoryState = fresh;
      return fresh;
    }

    const state = buildFreshState();
    const catalogMap = {};
    const customerMap = {};
    const actions = [];
    const dispatches = [];
    const audits = [];
    const chatsLoaded = {};

    for (const raw of items) {
      const { pk = "", sk = "", ...clean } = raw;
      if (pk === "CATALOG") catalogMap[sk] = clean;
      else if (pk === "CUSTOMER") customerMap[sk] = clean;
      else if (pk === "CONFIG" && sk === "GUARDRAILS") Object.assign(state.guardrails, clean);
      else if (pk === "METRICS" && sk === "GLOBAL") Object.assign(state.metrics, clean);
      else if (pk === "ACTION") actions.push({ sk, ...clean });
      else if (pk === "DISPATCH") dispatches.push(clean);
      else if (pk === "AUDIT") audits.push(clean);
      else if (pk.startsWith("CHAT#")) {
        const cid = pk.slice(5);
        chatsLoaded[cid] = chatsLoaded[cid] || [];
        chatsLoaded[cid].push(clean);
      }
    }

    if (Object.keys(catalogMap).length) {
      state.catalog = Object.keys(catalogMap).sort().map(k => catalogMap[k]);
    }
    if (Object.keys(customerMap).length) {
      state.customers = Object.keys(customerMap).sort().map(k => customerMap[k]);
    }
    if (actions.length) {
      actions.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
      state.actions = actions;
    }
    if (dispatches.length) {
      dispatches.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
      state.dispatch_orders = dispatches;
    }
    if (audits.length) {
      audits.sort((a, b) => (b.timestamp || "").localeCompare(a.timestamp || ""));
      state.audit_log = audits;
    }
    for (const [cid, msgs] of Object.entries(chatsLoaded)) {
      msgs.sort((a, b) => (a.timestamp || "").localeCompare(b.timestamp || ""));
      state.chats[cid] = msgs;
    }

    status.storage_mode = "dynamodb";
    memoryState = state;
    return state;
  } catch (err) {
    status.storage_mode = "local_fallback";
    status.last_aws_error = `DynamoDB load fallback: ${err.message}`;
    return memoryState;
  }
}

function extractJson(rawText) {
  const cleaned = String(rawText || "")
    .trim()
    .replace(/^```(?:json)?\s*/i, "")
    .replace(/\s*```$/, "");
  try {
    return JSON.parse(cleaned);
  } catch {
    const m = cleaned.match(/\{[\s\S]*\}/);
    if (m) return JSON.parse(m[0]);
    throw new Error("Invalid JSON from Bedrock");
  }
}

async function invokeBedrockJson(rt, systemPrompt, userPrompt, status) {
  if (!rt.bedrock) return { parsed: null, source: "local_fallback" };

  const candidates = [rt.modelId];
  const extras = rt.region.startsWith("ap-")
    ? ["apac.amazon.nova-lite-v1:0", "apac.amazon.nova-micro-v1:0", "amazon.nova-lite-v1:0", "global.amazon.nova-2-lite-v1:0"]
    : ["us.amazon.nova-lite-v1:0", "amazon.nova-lite-v1:0", "us.amazon.nova-micro-v1:0"];
  for (const e of extras) {
    if (!candidates.includes(e)) candidates.push(e);
  }

  for (const mid of candidates) {
    try {
      const resp = await rt.bedrock.send(new ConverseCommand({
        modelId: mid,
        system: [{ text: systemPrompt }],
        messages: [{ role: "user", content: [{ text: userPrompt }] }],
        inferenceConfig: { maxTokens: 700, temperature: 0.2 },
      }));
      const blocks = resp?.output?.message?.content || [];
      const text = blocks.map(b => b.text || "").join("");
      const parsed = extractJson(text);
      status.ai_mode = "aws_bedrock";
      status.model_id = mid;
      return { parsed, source: "aws_bedrock" };
    } catch (err) {
      status.last_aws_error = `Bedrock (${mid}) fallback: ${err.message}`;
    }
  }
  status.ai_mode = "local_fallback";
  return { parsed: null, source: "local_fallback" };
}

function normalizeAnalysis(state, raw, customer) {
  const g = state.guardrails;
  const bySku = Object.fromEntries(state.catalog.map(s => [s.sku, s]));

  let intent = String(raw.intent || "INQUIRY").toUpperCase();
  if (!["ORDER", "INQUIRY", "COMPLAINT", "REORDER"].includes(intent)) intent = "INQUIRY";

  const matchedSku = bySku[raw.matched_sku] ? raw.matched_sku : null;
  let qty = Math.max(0, parseInt(raw.quantity || 0, 10) || 0);
  if (matchedSku && qty === 0 && (intent === "ORDER" || intent === "REORDER")) qty = 1;
  if (intent === "COMPLAINT") qty = 0;

  const rtos = Number(customer.rto_returns || 0);
  const cutoff = Number(g.cod_risk_threshold || 2);
  let codRisk = "LOW";
  let codReason = `${customer.completed_orders || 0} successful deliveries, 0 returns.`;
  if (rtos >= cutoff) {
    codRisk = "HIGH";
    codReason = `${rtos} prior COD Return-to-Origin refusals (cutoff >= ${cutoff}). Phone verification required.`;
  } else if (rtos >= 1) {
    codRisk = "MEDIUM";
    codReason = `${rtos} past RTO return. Confirm full street address before shipping.`;
  }

  const skuObj = matchedSku ? bySku[matchedSku] : null;
  const baseValue = skuObj && qty > 0 ? skuObj.price_pkr * qty : Number(raw.base_value_pkr || 0);
  const upsellApplied = Boolean(raw.upsell_applied) && codRisk !== "HIGH" && intent !== "COMPLAINT";
  let upsellSku = upsellApplied && bySku[raw.upsell_sku] ? raw.upsell_sku : (upsellApplied && skuObj ? skuObj.upsell_sku : null);
  let upsellLift = upsellApplied ? Math.max(0, Number(raw.upsell_lift_pkr || 0)) : 0;
  if (upsellApplied && upsellLift === 0 && skuObj) {
    upsellLift = Math.max(0, skuObj.upsell_bundle_price_pkr - skuObj.price_pkr);
  }

  return {
    intent,
    matched_sku: matchedSku,
    quantity: qty,
    detected_city: raw.detected_city || customer.city || "Islamabad",
    cod_risk_flag: codRisk,
    cod_risk_reason: raw.cod_risk_reason || codReason,
    upsell_applied: upsellApplied,
    upsell_sku: upsellSku,
    base_value_pkr: baseValue,
    upsell_lift_pkr: upsellLift,
    confidence_score: Math.max(0.5, Math.min(0.99, Number(raw.confidence_score || 0.93))),
    owner_summary: String(raw.owner_summary || `${intent} detected from ${customer.name}.`),
    draft_reply_roman_urdu: String(raw.draft_reply_roman_urdu || "Assalam-o-Alaikum! Ji zaroor, aap apna complete address confirm kar dein."),
  };
}

function localFallbackAnalyze(state, customer, message, isVoice) {
  const g = state.guardrails;
  const text = message.toLowerCase();
  const isUrdu = /[\u0600-\u06FF]/.test(message);
  const complaintKws = ["nahi aya", "nhi aya", "late", "parcel", "delay", "kya scene", "complaint", "damaged", "refund", "tracking", "پارسل", "شکایت"];
  const isComplaint = complaintKws.some(kw => text.includes(kw));

  const cities = {
    "f-10": "Islamabad (F-10)", f10: "Islamabad (F-10)", islamabad: "Islamabad", isb: "Islamabad",
    lahore: "Lahore", lhr: "Lahore", karachi: "Karachi", khi: "Karachi",
    rawalpindi: "Rawalpindi", pindi: "Rawalpindi", peshawar: "Peshawar", "پشاور": "Peshawar",
    faisalabad: "Faisalabad", multan: "Multan",
  };
  let city = customer.city || "Islamabad";
  for (const [k, v] of Object.entries(cities)) {
    if (text.includes(k)) { city = v; break; }
  }

  const matched = state.catalog.find(s =>
    text.includes(s.sku.toLowerCase()) ||
    text.includes(s.name.toLowerCase()) ||
    (s.aliases || []).some(a => text.includes(a))
  ) || null;

  let qty = 1;
  const numM = text.match(/\b([1-9])\b/);
  if (numM) qty = parseInt(numM[1], 10);
  else if (text.includes("do ") || text.includes("two ")) qty = 2;
  else if (text.includes("teen ") || text.includes("three ")) qty = 3;

  const rtos = Number(customer.rto_returns || 0);
  const cutoff = Number(g.cod_risk_threshold || 2);
  const codRisk = rtos >= cutoff ? "HIGH" : (rtos >= 1 ? "MEDIUM" : "LOW");
  const codReason = codRisk === "HIGH"
    ? `${rtos} prior COD RTO refusals (cutoff >= ${cutoff}). Hold for phone verification.`
    : `${customer.completed_orders || 0} successful orders, ${rtos} returns.`;

  const first = customer.name.split(" ")[0];

  if (isComplaint) {
    return {
      intent: "COMPLAINT", matched_sku: null, quantity: 0, detected_city: city,
      cod_risk_flag: codRisk, cod_risk_reason: codReason,
      upsell_applied: false, upsell_sku: null, base_value_pkr: 0, upsell_lift_pkr: 0,
      confidence_score: 0.94,
      owner_summary: `Delivery delay complaint from ${customer.name} (${city}). Apology & tracking follow-up drafted.`,
      draft_reply_roman_urdu: `Assalam-o-Alaikum ${first}! Delay ke liye maazrat. Hum ne aapka parcel priority par courier team ke saath track karwa diya hai — 15 minute mein exact update share kar dete hain.`,
    };
  }

  if (!matched) {
    return {
      intent: "INQUIRY", matched_sku: null, quantity: 0, detected_city: city,
      cod_risk_flag: codRisk, cod_risk_reason: codReason,
      upsell_applied: false, upsell_sku: null, base_value_pkr: 0, upsell_lift_pkr: 0,
      confidence_score: 0.87,
      owner_summary: `General inquiry from ${customer.name} (${city}).`,
      draft_reply_roman_urdu: `Assalam-o-Alaikum ${first}! ${city} ke liye standard COD Rs. ${g.standard_shipping_pkr} hai aur Rs. ${g.free_shipping_threshold_pkr.toLocaleString()} se upar FREE delivery hai. Batayein kaunsa product order karna hai?`,
    };
  }

  const baseVal = matched.price_pkr * qty;
  if (codRisk === "HIGH") {
    return {
      intent: "ORDER", matched_sku: matched.sku, quantity: qty, detected_city: city,
      cod_risk_flag: "HIGH", cod_risk_reason: codReason,
      upsell_applied: false, upsell_sku: null, base_value_pkr: baseVal, upsell_lift_pkr: 0,
      confidence_score: 0.96,
      owner_summary: `HIGH COD RISK: ${customer.name} requested ${qty}x ${matched.name} to ${city} (${rtos} prior RTOs).`,
      draft_reply_roman_urdu: `Assalam-o-Alaikum ${first} bhai! Aap ka ${qty}x ${matched.name} (Rs. ${baseVal.toLocaleString()}) available hai. Store policy ke mutabiq quick phone verification ya Rs. 500 advance ke baad parcel aaj hi dispatch kar diya jayega.`,
    };
  }

  const upsellObj = state.catalog.find(s => s.sku === matched.upsell_sku);
  let upsellLift = 0;
  let upsellText = "";
  if (upsellObj && qty === 1) {
    const mrp = matched.price_pkr + upsellObj.price_pkr;
    const minPrice = Math.round(mrp * (1 - g.max_discount_pct / 100));
    const bundlePrice = Math.max(matched.upsell_bundle_price_pkr, minPrice);
    const save = Math.max(0, mrp - bundlePrice);
    upsellLift = Math.max(0, bundlePrice - matched.price_pkr);
    upsellText = ` Special Bundle Offer: ${upsellObj.name} saath add karein sirf Rs. ${bundlePrice.toLocaleString()} mein (Rs. ${save.toLocaleString()} bachat + FREE COD)!`;
  }

  const reply = isUrdu
    ? `السلام علیکم ${first}! جی بالکل، ${qty} عدد ${matched.name} (Rs. ${baseVal.toLocaleString()}) اسٹاک میں موجود ہے اور ${city} میں COD دستیاب ہے۔${upsellText} برائے مہربانی مکمل پتہ کنفرم کر دیں!`
    : `Assalam-o-Alaikum ${first}! Ji bilkul, ${qty}x ${matched.name} (Rs. ${baseVal.toLocaleString()}) in-stock hai aur ${city} mein COD available hai.${upsellText} Confirm kar dein aur apna address share kar dein!`;

  return {
    intent: "ORDER", matched_sku: matched.sku, quantity: qty, detected_city: city,
    cod_risk_flag: codRisk, cod_risk_reason: codReason,
    upsell_applied: upsellLift > 0, upsell_sku: upsellLift > 0 && upsellObj ? upsellObj.sku : null,
    base_value_pkr: baseVal, upsell_lift_pkr: upsellLift, confidence_score: 0.93,
    owner_summary: `ORDER${isVoice ? " [Voice]" : ""}: ${qty}x ${matched.name} to ${city} (Stock: ${matched.stock})${upsellLift > 0 ? ` • Upsell +Rs. ${upsellLift.toLocaleString()}` : ""}`,
    draft_reply_roman_urdu: reply,
  };
}

function sortActions(actions) {
  const statusOrder = { PENDING_APPROVAL: 0, APPROVED: 1, HELD: 2 };
  return [...actions]
    .sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""))
    .sort((a, b) => {
      const sDiff = (statusOrder[a.status] ?? 3) - (statusOrder[b.status] ?? 3);
      if (sDiff !== 0) return sDiff;
      const rA = a.analysis?.cod_risk_flag === "HIGH" ? 0 : (a.card_type === "SUPPLIER_RESTOCK" ? 1 : 2);
      const rB = b.analysis?.cod_risk_flag === "HIGH" ? 0 : (b.card_type === "SUPPLIER_RESTOCK" ? 1 : 2);
      return rA - rB;
    });
}

function jsonResp(data, code = 200) {
  return new Response(JSON.stringify(data), {
    status: code,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

export default async (req) => {
  const url = new URL(req.url);
  const path = url.pathname.replace(/\/+$/, "");
  const method = req.method.toUpperCase();

  const rt = getAwsRuntime();
  const status = {
    has_aws_keys: rt.hasKeys,
    region: rt.region,
    table_name: rt.tableName,
    model_id: rt.modelId,
    storage_mode: rt.hasKeys ? "dynamodb" : "local_fallback",
    ai_mode: rt.hasKeys ? "aws_bedrock" : "local_fallback",
    last_aws_error: null,
  };

  try {
    if (method === "GET" && path === "/api/health") {
      await loadState(rt, status);
      return jsonResp({ status: "ok", aws: status });
    }

    const state = await loadState(rt, status);

    if (method === "GET" && path === "/api/state") {
      return jsonResp({ ...state, actions: sortActions(state.actions), aws_status: status });
    }

    if (method === "POST" && path === "/api/webhook/message") {
      const body = await req.json();
      const customer = state.customers.find(c => c.customer_id === body.customer_id);
      if (!customer) return jsonResp({ detail: "Customer not found" }, 404);
      const msgText = String(body.message || "").trim();
      if (!msgText) return jsonResp({ detail: "Message required" }, 400);
      const isVoice = Boolean(body.is_voice);
      const nowIso = new Date().toISOString();

      const inMsg = {
        id: `msg-${crypto.randomBytes(4).toString("hex")}`,
        sender: "customer",
        text: msgText,
        timestamp: nowIso,
        is_voice: isVoice,
      };
      state.chats[customer.customer_id] = state.chats[customer.customer_id] || [];
      state.chats[customer.customer_id].push(inMsg);
      await ddbPut(rt, `CHAT#${customer.customer_id}`, `${nowIso}_${inMsg.id}`, inMsg, status);

      const g = state.guardrails;
      const sysPrompt = `You are Vapsi AI, an operations and revenue co-pilot for Pakistani SMBs selling via WhatsApp.
STORE CATALOG: ${JSON.stringify(state.catalog.map(({ aliases, ...rest }) => rest))}
CUSTOMER PROFILE: ${JSON.stringify(customer)}
STORE GUARDRAILS: Max discount ${g.max_discount_pct}%, Standard Shipping PKR ${g.standard_shipping_pkr} (Free >= PKR ${g.free_shipping_threshold_pkr}), High COD Risk >= ${g.cod_risk_threshold} RTOs.
INSTRUCTIONS: Parse Roman Urdu/Urdu/English message, check stock & COD risk, suggest margin-accretive bundle upsell (no upsell if HIGH risk or COMPLAINT), and draft a natural Roman Urdu (or Urdu if user wrote Urdu) reply. Return ONLY valid JSON with keys: intent, matched_sku, quantity, detected_city, cod_risk_flag, cod_risk_reason, upsell_applied, upsell_sku, base_value_pkr, upsell_lift_pkr, confidence_score, owner_summary, draft_reply_roman_urdu.`;

      const userPrompt = `Incoming WhatsApp message from ${customer.name} (${customer.city}): ${isVoice ? "[VOICE NOTE] " : ""}${msgText}`;
      const { parsed, source } = await invokeBedrockJson(rt, sysPrompt, userPrompt, status);
      const analysis = parsed && parsed.draft_reply_roman_urdu
        ? normalizeAnalysis(state, parsed, customer)
        : localFallbackAnalyze(state, customer, msgText, isVoice);

      const actionId = `ACT-${crypto.randomBytes(4).toString("hex").toUpperCase()}`;
      const card = {
        action_id: actionId,
        sk: `${nowIso}_${actionId}`,
        card_type: analysis.cod_risk_flag === "HIGH" ? "HIGH_RISK_ORDER" : (analysis.intent === "COMPLAINT" ? "COMPLAINT" : "CUSTOMER_MESSAGE"),
        status: "PENDING_APPROVAL",
        customer_id: customer.customer_id,
        customer_name: customer.name,
        customer_phone: customer.phone,
        customer_message: msgText,
        is_voice: isVoice,
        ai_source: source,
        created_at: nowIso,
        analysis,
      };
      state.actions.unshift(card);
      await ddbPut(rt, "ACTION", card.sk, card, status);

      return jsonResp({ action: card, state: { ...state, actions: sortActions(state.actions), aws_status: status } });
    }

    const approveMatch = path.match(/^\/api\/actions\/([^/]+)\/approve$/);
    if (method === "POST" && approveMatch) {
      const actionId = decodeURIComponent(approveMatch[1]);
      const body = await req.json().catch(() => ({}));
      const card = state.actions.find(a => a.action_id === actionId);
      if (!card) return jsonResp({ detail: "Action card not found" }, 404);
      if (card.status !== "PENDING_APPROVAL") return jsonResp({ detail: `Card already ${card.status}` }, 400);

      const a = card.analysis;
      if (a.cod_risk_flag === "HIGH" && !body.phone_verified) {
        return jsonResp({ detail: "Rule 3 Safety Gate: Confirm phone verification before approving a HIGH COD risk order." }, 400);
      }

      const nowIso = new Date().toISOString();
      const orig = a.draft_reply_roman_urdu || "";
      const finalReply = String(body.edited_reply || orig).trim();
      const wasEdited = Boolean(body.edited_reply && body.edited_reply.trim() !== orig.trim());

      card.status = "APPROVED";
      card.approved_at = nowIso;
      card.final_reply_sent = finalReply;
      card.edited_by_human = wasEdited;

      state.metrics.cards_approved += 1;
      state.metrics.time_saved_minutes = Math.round((state.metrics.time_saved_minutes + 3.8) * 10) / 10;

      const skuItem = a.matched_sku ? state.catalog.find(s => s.sku === a.matched_sku) : null;
      const qty = Number(a.quantity || 0);
      let triggeredRestock = null;

      if (card.card_type === "SUPPLIER_RESTOCK") {
        if (skuItem) {
          skuItem.stock += qty;
          await ddbPut(rt, "CATALOG", skuItem.sku, skuItem, status);
        }
      } else if (card.card_type === "RETENTION_NUDGE") {
        if (card.customer_id) {
          const outMsg = { id: `reply-${crypto.randomBytes(4).toString("hex")}`, sender: "merchant", text: finalReply, timestamp: nowIso, action_id: actionId, is_voice: false };
          state.chats[card.customer_id] = state.chats[card.customer_id] || [];
          state.chats[card.customer_id].push(outMsg);
          await ddbPut(rt, `CHAT#${card.customer_id}`, `${nowIso}_${outMsg.id}`, outMsg, status);
        }
        state.metrics.retention_revenue_pkr += Number(a.base_value_pkr || 0);
      } else {
        if (card.customer_id) {
          const outMsg = { id: `reply-${crypto.randomBytes(4).toString("hex")}`, sender: "merchant", text: finalReply, timestamp: nowIso, action_id: actionId, is_voice: false };
          state.chats[card.customer_id] = state.chats[card.customer_id] || [];
          state.chats[card.customer_id].push(outMsg);
          await ddbPut(rt, `CHAT#${card.customer_id}`, `${nowIso}_${outMsg.id}`, outMsg, status);
        }
        if ((a.intent === "ORDER" || a.intent === "REORDER") && skuItem && qty > 0) {
          if (skuItem.stock < qty) return jsonResp({ detail: `Insufficient stock for ${skuItem.name}` }, 400);
          skuItem.stock -= qty;
          await ddbPut(rt, "CATALOG", skuItem.sku, skuItem, status);

          state.metrics.orders_processed += 1;
          const lift = (body.include_upsell !== false && a.upsell_applied) ? Number(a.upsell_lift_pkr || 0) : 0;
          state.metrics.aov_lift_pkr += lift;

          const total = Number(a.base_value_pkr || skuItem.price_pkr * qty) + lift;
          const ship = total >= state.guardrails.free_shipping_threshold_pkr ? 0 : state.guardrails.standard_shipping_pkr;
          const disp = {
            dispatch_id: `DSP-${crypto.randomBytes(3).toString("hex").toUpperCase()}`,
            action_id: actionId,
            customer_name: card.customer_name,
            customer_phone: card.customer_phone,
            city: a.detected_city || "Islamabad",
            sku: skuItem.sku,
            product_name: skuItem.name,
            quantity: qty,
            upsell_added: lift > 0,
            cod_amount_pkr: total + ship,
            shipping_pkr: ship,
            risk_flag: a.cod_risk_flag || "LOW",
            created_at: nowIso,
          };
          state.dispatch_orders.unshift(disp);
          await ddbPut(rt, "DISPATCH", disp.dispatch_id, disp, status);

          const lowCut = Number(state.guardrails.low_stock_threshold || 6);
          const alreadyRestock = state.actions.some(x => x.card_type === "SUPPLIER_RESTOCK" && x.status === "PENDING_APPROVAL" && x.analysis?.matched_sku === skuItem.sku);
          if (skuItem.stock <= lowCut && !alreadyRestock) {
            const rid = `ACT-${crypto.randomBytes(4).toString("hex").toUpperCase()}`;
            const reorderQty = 25;
            triggeredRestock = {
              action_id: rid,
              sk: `${nowIso}_${rid}`,
              card_type: "SUPPLIER_RESTOCK",
              status: "PENDING_APPROVAL",
              customer_id: null,
              customer_name: state.store.supplier_name,
              customer_phone: state.store.supplier_phone,
              customer_message: `[AUTO ALERT] ${skuItem.name} dropped to ${skuItem.stock} units.`,
              is_voice: false,
              ai_source: status.ai_mode,
              created_at: nowIso,
              analysis: {
                intent: "SUPPLIER_RESTOCK", matched_sku: skuItem.sku, quantity: reorderQty,
                detected_city: "Lahore Warehouse", cod_risk_flag: "LOW", cod_risk_reason: "Verified wholesale supplier.",
                upsell_applied: false, upsell_sku: null, base_value_pkr: skuItem.cogs_pkr * reorderQty, upsell_lift_pkr: 0,
                confidence_score: 0.99,
                owner_summary: `LOW STOCK ALERT: ${skuItem.name} down to ${skuItem.stock} units. Drafted restock PO (+${reorderQty} units).`,
                draft_reply_roman_urdu: `Assalam-o-Alaikum! GlowPK Naturals se baat kar rahe hain. ${skuItem.name} (${skuItem.sku}) ka stock sirf ${skuItem.stock} units reh gaya hai. Please ${reorderQty} units ka urgent restock batch dispatch confirm kar dein.`,
              },
            };
            state.actions.unshift(triggeredRestock);
            await ddbPut(rt, "ACTION", triggeredRestock.sk, triggeredRestock, status);
          }
        }
      }

      const audit = {
        audit_id: `${nowIso}_${crypto.randomBytes(3).toString("hex")}`,
        action_id: actionId,
        decision: card.card_type === "SUPPLIER_RESTOCK" ? "APPROVED_RESTOCK" : (wasEdited ? "EDITED_AND_APPROVED" : "APPROVED"),
        edited_by_human: wasEdited,
        summary: `Approved ${a.intent} for ${card.customer_name}.`,
        timestamp: nowIso,
      };
      state.audit_log.unshift(audit);
      await Promise.all([
        ddbPut(rt, "ACTION", card.sk, card, status),
        ddbPut(rt, "METRICS", "GLOBAL", state.metrics, status),
        ddbPut(rt, "AUDIT", audit.audit_id, audit, status),
      ]);

      return jsonResp({ action: card, triggered_restock_card: triggeredRestock, state: { ...state, actions: sortActions(state.actions), aws_status: status } });
    }

    const rejectMatch = path.match(/^\/api\/actions\/([^/]+)\/reject$/);
    if (method === "POST" && rejectMatch) {
      const actionId = decodeURIComponent(rejectMatch[1]);
      const body = await req.json().catch(() => ({}));
      const card = state.actions.find(a => a.action_id === actionId);
      if (!card) return jsonResp({ detail: "Action card not found" }, 404);
      if (card.status !== "PENDING_APPROVAL") return jsonResp({ detail: `Card already ${card.status}` }, 400);

      const nowIso = new Date().toISOString();
      card.status = "HELD";
      card.held_at = nowIso;
      card.hold_reason = body.reason || "Held by merchant";
      state.metrics.cards_held += 1;
      if (card.analysis?.cod_risk_flag === "HIGH") state.metrics.rto_fees_saved_pkr += 450;

      const audit = {
        audit_id: `${nowIso}_${crypto.randomBytes(3).toString("hex")}`,
        action_id: actionId,
        decision: "HELD",
        edited_by_human: false,
        summary: `Held ${card.card_type} for ${card.customer_name} — zero message sent, zero stock touched.`,
        timestamp: nowIso,
      };
      state.audit_log.unshift(audit);
      await Promise.all([
        ddbPut(rt, "ACTION", card.sk, card, status),
        ddbPut(rt, "METRICS", "GLOBAL", state.metrics, status),
        ddbPut(rt, "AUDIT", audit.audit_id, audit, status),
      ]);

      return jsonResp({ action: card, state: { ...state, actions: sortActions(state.actions), aws_status: status } });
    }

    if (method === "POST" && path === "/api/demo/time-travel") {
      state.metrics.simulated_day_offset += 30;
      const offset = state.metrics.simulated_day_offset;
      const bySku = Object.fromEntries(state.catalog.map(s => [s.sku, s]));
      const nowIso = new Date().toISOString();
      let count = 0;

      for (const c of state.customers) {
        if (!c.last_purchased_sku || c.days_since_last_order == null || c.risk_profile === "HIGH") continue;
        const sku = bySku[c.last_purchased_sku];
        if (!sku) continue;
        const elapsed = Number(c.days_since_last_order) + offset;
        if (elapsed < sku.replenishment_days) continue;
        if (state.actions.some(a => a.card_type === "RETENTION_NUDGE" && a.status === "PENDING_APPROVAL" && a.customer_id === c.customer_id)) continue;

        const disc = Math.min(10, state.guardrails.max_discount_pct);
        const twoPack = Math.round(sku.price_pkr * 2 * (1 - disc / 100));
        const sysPrompt = `You are Vapsi AI drafting a warm Roman Urdu WhatsApp reorder reminder for GlowPK Naturals. Max discount ${state.guardrails.max_discount_pct}%. Return ONLY valid JSON: {"owner_summary":"string","draft_reply_roman_urdu":"string","projected_revenue_pkr":number}`;
        const userPrompt = `Customer ${c.name} (${c.city}) bought ${sku.name} (Rs. ${sku.price_pkr}) ${elapsed} days ago (cycle ${sku.replenishment_days}d). Offer 1 bottle Rs. ${sku.price_pkr} or 2-pack Rs. ${twoPack} (${disc}% off).`;
        const { parsed, source } = await invokeBedrockJson(rt, sysPrompt, userPrompt, status);

        const first = c.name.split(" ")[0];
        const summary = parsed?.owner_summary || `Replenishment overdue: ${c.name} bought ${sku.name} ${elapsed} days ago (cycle: ${sku.replenishment_days}d).`;
        const reply = parsed?.draft_reply_roman_urdu || `Assalam-o-Alaikum ${first}! Aap ki ${sku.name} ki bottle taqreeban khatam hone wali hogi (${elapsed} din ho gaye hain). Aaj reorder karein — 1 bottle Rs. ${sku.price_pkr.toLocaleString()} ya 2-pack sirf Rs. ${twoPack.toLocaleString()} (${disc}% off + FREE COD)! Kya hum ${c.city} dispatch kar dein?`;
        const rev = Number(parsed?.projected_revenue_pkr || sku.price_pkr);

        const rid = `RET-${crypto.randomBytes(4).toString("hex").toUpperCase()}`;
        const card = {
          action_id: rid, sk: `${nowIso}_${rid}`, card_type: "RETENTION_NUDGE", status: "PENDING_APPROVAL",
          customer_id: c.customer_id, customer_name: c.name, customer_phone: c.phone,
          customer_message: `[+30 DAYS RETENTION TRIGGER] Last ordered ${sku.name} ${elapsed} days ago.`,
          is_voice: false, ai_source: source, created_at: nowIso,
          analysis: {
            intent: "REORDER", matched_sku: sku.sku, quantity: 1, detected_city: c.city,
            cod_risk_flag: c.risk_profile || "LOW", cod_risk_reason: `${c.completed_orders} orders, ${c.rto_returns} returns.`,
            upsell_applied: true, upsell_sku: sku.sku, base_value_pkr: rev, upsell_lift_pkr: 0,
            confidence_score: 0.95, owner_summary: summary, draft_reply_roman_urdu: reply,
          },
        };
        state.actions.unshift(card);
        await ddbPut(rt, "ACTION", card.sk, card, status);
        count += 1;
      }

      await ddbPut(rt, "METRICS", "GLOBAL", state.metrics, status);
      return jsonResp({ simulated_day_offset: offset, cards_generated: count, state: { ...state, actions: sortActions(state.actions), aws_status: status } });
    }

    if (method === "POST" && path === "/api/guardrails") {
      const body = await req.json();
      state.guardrails.max_discount_pct = Number(body.max_discount_pct ?? 15);
      state.guardrails.cod_risk_threshold = Number(body.cod_risk_threshold ?? 2);
      state.guardrails.free_shipping_threshold_pkr = Number(body.free_shipping_threshold_pkr ?? 3000);
      state.guardrails.low_stock_threshold = Number(body.low_stock_threshold ?? 6);
      await ddbPut(rt, "CONFIG", "GUARDRAILS", state.guardrails, status);
      return jsonResp({ guardrails: state.guardrails, state: { ...state, actions: sortActions(state.actions), aws_status: status } });
    }

    if (method === "POST" && path === "/api/demo/reset") {
      if (rt.ddb) {
        try {
          const scan = await rt.ddb.send(new ScanCommand({ TableName: rt.tableName, ProjectionExpression: "pk, sk" }));
          const deletes = (scan.Items || []).map(i => ({ DeleteRequest: { Key: { pk: i.pk, sk: i.sk } } }));
          if (deletes.length) await batchWriteAll(rt, deletes);
        } catch (err) {
          status.last_aws_error = `Reset warning: ${err.message}`;
        }
      }
      memoryState = buildFreshState();
      await syncFullStateToDdb(rt, memoryState, status);
      return jsonResp({ status: "reset_complete", state: { ...memoryState, aws_status: status } });
    }

    return jsonResp({ detail: `Route not found: ${method} ${path}` }, 404);
  } catch (err) {
    return jsonResp({ detail: err.message || "Internal server error" }, 500);
  }
};

export const config = {
  path: "/api/*",
};
