import os
import requests
import json
from datetime import datetime
from google.cloud import firestore
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    PushMessageRequest,
    TextMessage,
    ImageMessage
)
from linebot.v3.messaging.rest import ApiException

# 加入 logger 方便在 GCP Logs 查看
import logging
logging.basicConfig(level=logging.INFO)

CWA_API_KEY = os.environ.get("CWA_API_KEY")
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
TARGET_USER_ID = os.environ.get("TARGET_USER_ID")

# 初始化檢查
if not all([CWA_API_KEY, LINE_CHANNEL_ACCESS_TOKEN, TARGET_USER_ID]):
    logging.error("Missing Environment Variables!")

db = firestore.Client()
DOC_REF = db.collection('quake_bot').document('status')

SOURCES = [
    {
        "url": f"https://opendata.cwa.gov.tw/api/v1/rest/datastore/E-A0015-001?Authorization={CWA_API_KEY}&limit=1",
        "db_field": "last_significant_id",
        "title": "顯著有感地震"
    },
    {
        "url": f"https://opendata.cwa.gov.tw/api/v1/rest/datastore/E-A0016-001?Authorization={CWA_API_KEY}&limit=1",
        "db_field": "last_small_id",
        "title": "小區域有感地震"
    }
]

configuration = Configuration(access_token=LINE_CHANNEL_ACCESS_TOKEN)

def get_db_status():
    try:
        doc = DOC_REF.get()
        if doc.exists:
            return doc.to_dict()
        logging.info("Document not found, creating new one later.")
        return {}
    except Exception as e:
        logging.error(f"Firestore Read Error: {e}")
        return {}

def update_db_status(updates):
    try:
        if updates:
            DOC_REF.set(updates, merge=True)
            logging.info(f"DB Updated: {updates}")
    except Exception as e:
        logging.error(f"Firestore Write Error: {e}")

def fetch_single_source(source_config):
    try:
        response = requests.get(source_config["url"], timeout=10) # 延長 timeout
        if response.status_code == 200:
            data = response.json()
            if data.get('records') and data['records'].get('Earthquake'):
                # 確保 list 不為空
                if len(data['records']['Earthquake']) > 0:
                    quake = data['records']['Earthquake'][0]
                    quake['custom_report_title'] = source_config["title"]
                    return quake
            else:
                logging.warning(f"API format changed or empty: {source_config['title']}")
        else:
            logging.error(f"API Error {response.status_code}: {response.text}")
    except Exception as e:
        logging.error(f"Fetch Error ({source_config['title']}): {e}")
    return None

def format_message_text(quake):
    info = quake['EarthquakeInfo']
    quake_no = quake.get('EarthquakeNo')
    
    # 優化編號顯示
    if quake_no and str(quake_no) not in ["None", ""]:
        no_str = f"(No.{quake_no})"
    else:
        no_str = ""
        
    title = quake.get('custom_report_title', '地震報告')

    msg = (
        f"【{title}】{no_str}\n"
        f"------------------\n"
        f"時間: {info['OriginTime']}\n"
        f"規模: M {info['EarthquakeMagnitude']['MagnitudeValue']}\n"
        f"深度: {info['FocalDepth']} km\n"
        f"位置: {info['Epicenter']['Location']}\n"
        f"------------------\n"
        f"※詳細資訊以氣象署發布為準"
    )
    return msg

def earthquake_monitor(request):
    print("Function triggered.")
    
    current_db_state = get_db_status()
    messages_to_push = []
    db_updates = {}
    
    for source in SOURCES:
        quake = fetch_single_source(source)
        
        if quake:
            qid = str(quake['EarthquakeInfo']['OriginTime'])
            
            last_recorded_id = current_db_state.get(source["db_field"])
            
            print(f"Checking {source['title']}: New({qid}) vs Old({last_recorded_id})")

            if qid != str(last_recorded_id):
                print(f"New Quake Found [{source['title']}]: {qid}")
                
                display_no = quake.get('EarthquakeNo')
                if display_no and str(display_no).endswith("000"):
                    quake['EarthquakeNo'] = None

                text_msg = TextMessage(text=format_message_text(quake))
                messages_to_push.append(text_msg)
                
                img_url = quake.get('ReportImageURI')
                if img_url and img_url.startswith('http'):
                    messages_to_push.append(ImageMessage(
                        original_content_url=img_url,
                        preview_image_url=img_url
                    ))
                
                db_updates[source["db_field"]] = qid
            else:
                print(f"No new data for {source['title']}")

    if messages_to_push:
        try:
            with ApiClient(configuration) as api_client:
                messaging_api = MessagingApi(api_client)
                
                if len(messages_to_push) > 5:
                    messages_to_push = messages_to_push[:5]

                logging.info(f"Pushing {len(messages_to_push)} messages to LINE...")
                messaging_api.push_message(PushMessageRequest(
                    to=TARGET_USER_ID,
                    messages=messages_to_push
                ))
            
            update_db_status(db_updates)
            return f"Sent {len(messages_to_push)} messages", 200
            
        except ApiException as e:
            logging.error(f"LINE API Error: {e}")
            return f"LINE API Error: {e}", 500
        except Exception as e:
            logging.error(f"Push General Error: {e}")
            return f"Error: {e}", 500
    else:
        return "No new quakes found.", 200
