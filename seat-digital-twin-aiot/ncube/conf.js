/**
 * nCube-Thyme-Nodejs Configuration
 * Project: MediaPipe 객체 탐지와 oneM2M 서버 연동을 활용한 강의실 자리 비움 감지 및 마인크래프트 디지털 트윈 시스템
 *
 * 사용 방법:
 * 1. 공식 nCube-Thyme-Nodejs 저장소 루트에 이 파일(conf.js)을 복사합니다.
 * 2. cse.host를 실제 Mobius 서버 PC의 IP 주소로 수정합니다.
 * 3. `node thyme.js`를 실행하면 SeatTwin-AE 및 seat_status, seat_alert_log 컨테이너가 자동 생성됩니다.
 */

var ip = require("ip");

var conf = {};
var cse = {};
var ae = {};
var cnt_arr = [];
var sub_arr = [];
var acp = {};

conf.useprotocol = 'http'; // 'http' | 'mqtt' | 'coap' | 'ws'
conf.sim = 'disable';      // 'enable' | 'disable'

// =========================================================================
// 1. CSE (Mobius IN-CSE Server) 설정
// =========================================================================
cse.host        = 'YOUR_MOBIUS_SERVER_IP'; // Mobius 서버 PC IP (예: '192.168.0.10')
cse.port        = '7579';
cse.name        = 'Mobius';
cse.id          = '/Mobius2';
cse.mqttport    = '1883';
cse.wsport      = '7577';

// =========================================================================
// 2. AE (Application Entity - SeatTwin-AE) 설정
// =========================================================================
ae.name         = 'SeatTwin-AE';
ae.id           = 'S' + ae.name; // SSeatTwin-AE
ae.parent       = '/' + cse.name;
ae.appid        = 'seat_digital_twin';
ae.port         = '9727';
ae.bodytype     = 'json'; // 'xml' | 'json' | 'cbor'
ae.tasport      = '3105'; // seat_monitor.py(TAS) 로컬 TCP 소켓 통신 포트

// =========================================================================
// 3. Container 설정 (실시간 상태 스트림 + 사석화 경보 이력 분리)
// =========================================================================
var count = 0;

cnt_arr[count] = {};
cnt_arr[count].parent = '/' + cse.name + '/' + ae.name;
cnt_arr[count++].name = 'seat_status';

cnt_arr[count] = {};
cnt_arr[count].parent = '/' + cse.name + '/' + ae.name;
cnt_arr[count++].name = 'seat_alert_log';

// =========================================================================
// 4. Subscription 설정 (미사용 시 주석 처리 유지)
// =========================================================================
/*
count = 0;
sub_arr[count] = {};
sub_arr[count].parent = '/' + cse.name + '/' + ae.name + '/' + cnt_arr[0].name;
sub_arr[count].name = 'sub-seat';
sub_arr[count++].nu = 'mqtt://' + cse.host + '/' + ae.id + '?ct=' + ae.bodytype;
*/

// =========================================================================
// 5. ACP (Access Control Policy) 기본 설정
// =========================================================================
acp.parent = '/' + cse.name + '/' + ae.name;
acp.name = 'acp-' + ae.name;
acp.id = ae.id;

conf.usesecure = 'disable';
if (conf.usesecure === 'enable') {
    cse.mqttport = '8883';
}

conf.cse = cse;
conf.ae = ae;
conf.cnt = cnt_arr;
conf.sub = sub_arr;
conf.acp = acp;

module.exports = conf;
