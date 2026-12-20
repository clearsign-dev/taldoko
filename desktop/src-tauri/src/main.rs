//! Taldoko — the desktop application.
//!
//! The window is a window. Every decision about what a transaction does is made
//! here, in Rust, by the same crates the command-line tool uses and the same
//! crates the security review examined. The front end sends a file across and
//! renders the answer; it has no opinion of its own, because a second opinion
//! about what a transaction does is the situation this whole project exists to
//! remove.
//!
//! The Rust reviewer takes text in and gives a review back without networking
//! or key access. The WebView can fetch records from Safe and persist UI settings.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
#![forbid(unsafe_code)]

use serde_json::{Value, json};

#[cfg(any(target_os = "macos", test))]
mod window_fit;

/// Review a Safe transaction given as JSON.
///
/// `chain_id` of 0 means the file must say. `version` is 0 for "work it out
/// from the hash", 1 for v1.1.x/v1.2.0, 3 for v1.3.0 and later. Other values are refused.
#[tauri::command]
fn review_transaction(
    json_text: String,
    chain_id: Value,
    version: u32,
) -> clearsign_api::ReviewResponse {
    // Existing callers send numbers. The window sends large IDs as decimal
    // strings so that crossing the JavaScript bridge cannot round them.
    let Some(chain_id) = chain_id
        .as_u64()
        .or_else(|| chain_id.as_str()?.parse().ok())
    else {
        return clearsign_api::ReviewResponse::refusal("Invalid chain ID");
    };
    clearsign_api::review_safe_json(&json_text, chain_id, version)
}

/// Pass the two original JSON texts through separately, including duplicate
/// keys. Serialize the u64 as text before the WebView parses the response.
#[tauri::command]
fn check_payments(plan: String, record: String) -> Value {
    match clearsign_api::payments::check_payments(&plan, &record) {
        Ok(report) => {
            let mut response = json!(report);
            response["chainId"] = Value::String(report.chain_id.to_string());
            response
        }
        Err(message) => json!(clearsign_api::ReviewResponse::refusal(message)),
    }
}

/// What the About panel and the footer say, taken from the build rather than
/// typed into the page, so the window cannot claim a version it is not.
#[tauri::command]
fn build_info() -> Value {
    json!({
        "version": env!("CARGO_PKG_VERSION"),
        "name": env!("CARGO_PKG_NAME"),
    })
}

fn main() {
    let builder = tauri::Builder::default();
    #[cfg(target_os = "macos")]
    let builder = builder.setup(|app| {
        use tauri::Manager;

        if let Some(window) = app.get_webview_window("main") {
            if let Err(error) = window_fit::fit(&window) {
                eprintln!("Could not adjust the initial window: {error}");
            }
        }
        Ok(())
    });
    builder
        .invoke_handler(tauri::generate_handler![
            review_transaction,
            check_payments,
            build_info
        ])
        .run(tauri::generate_context!())
        .expect("the application could not start");
}

#[cfg(test)]
mod tests {
    use super::*;

    const PLAN: &str =
        include_str!("../../../signing-core/crates/clearsign-api/examples/payments.json");
    const RECORD: &str =
        include_str!("../../../signing-core/crates/clearsign-api/examples/safe-250.json");

    #[test]
    fn payment_bridge_retains_the_candidate_and_exact_difference() {
        let changed = PLAN.replacen("b96ecfa6", "b96ecfa7", 1);
        let reply = check_payments(changed, RECORD.into());
        assert_eq!(reply["chainId"], "1");
        assert_eq!(reply["changes"].as_array().unwrap().len(), 1);
        assert_eq!(reply["changes"][0]["field"], "Payment 1 · recipient");
        let candidate = &reply["candidate"];
        assert_eq!(candidate["severity"], "blind");
        assert_eq!(candidate["hashConfirmed"], true);
        assert_eq!(
            candidate["mustAcknowledge"][0]["code"],
            "SELECTOR_IS_NOT_BEHAVIOUR"
        );
        assert_eq!(
            candidate["hash"],
            review_transaction(RECORD.into(), json!(1), 3).hash.unwrap()
        );
    }

    #[test]
    fn payment_refusals_do_not_include_a_result() {
        for (plan, record) in [
            (PLAN.replacen('{', r#"{"nonce":"1","#, 1), RECORD.into()),
            (PLAN.into(), RECORD.replacen('{', r#"{"nonce":1,"#, 1)),
            (
                " ".repeat(clearsign_api::payments::MAX_PLAN_BYTES + 1),
                RECORD.into(),
            ),
            (PLAN.into(), " ".repeat(clearsign_api::MAX_RECORD_BYTES + 1)),
        ] {
            let reply = check_payments(plan, record);
            assert_eq!(reply["ok"], false);
            assert_eq!(reply["severity"], "refused");
            assert!(reply["message"].is_string());
            for key in ["candidate", "changes", "hash", "payments"] {
                assert!(reply.get(key).is_none());
            }
        }
    }

    #[test]
    fn large_chain_ids_round_trip_as_decimal_text() {
        let mut plan: Value = serde_json::from_str(PLAN).unwrap();
        let mut record: Value = serde_json::from_str(RECORD).unwrap();
        plan["chainId"] = json!(u64::MAX);
        plan["executor"] = json!("direct");
        plan["payments"].as_array_mut().unwrap().truncate(1);
        record.as_object_mut().unwrap().remove("safeTxHash");
        record["operation"] = json!(0);
        record["to"] = plan["payments"][0]["token"].clone();
        let data = record["data"]
            .as_str()
            .unwrap()
            .split_once("a9059cbb")
            .unwrap()
            .1;
        record["data"] = json!(format!("0xa9059cbb{}", &data[..128]));
        let reply = check_payments(plan.to_string(), record.to_string());
        assert_eq!(reply["chainId"], u64::MAX.to_string());
        assert_eq!(reply["changes"], json!([]));
        let single = review_transaction(record.to_string(), reply["chainId"].clone(), 3);
        assert_eq!(reply["candidate"]["hash"], single.hash.unwrap());
        assert_eq!(reply["candidate"]["hashConfirmed"], false);
    }
}
