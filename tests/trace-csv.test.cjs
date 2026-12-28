const test = require('node:test');
const assert = require('node:assert/strict');
const traceCsv = require('../docs/trace-csv.js');

test('exports a stable header for an empty trace', () => {
  assert.equal(traceCsv([]), 'sim_ms,cc,aqm,scenario,buffer_packets,queue_packets,delivered,drops,ecn_marks\r\n');
});

test('exports samples in order with CSV quoting', () => {
  const csv = traceCsv([{sim_ms: 20, cc: 'cubic', aqm: 'drop,tail', scenario: 'a"b',
    buffer_packets: 60, queue_packets: 4, delivered: 10, drops: 2, ecn_marks: 1}]);
  assert.match(csv, /20,cubic,"drop,tail","a""b",60,4,10,2,1\r\n$/);
});
