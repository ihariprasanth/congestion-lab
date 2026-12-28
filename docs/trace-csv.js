(function (root) {
  const fields = ['sim_ms', 'cc', 'aqm', 'scenario', 'buffer_packets',
    'queue_packets', 'delivered', 'drops', 'ecn_marks'];
  const escape = (value) => {
    const text = String(value ?? '');
    return /[",\r\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  };
  const traceCsv = (rows) => [fields.join(','), ...rows.map(
    (row) => fields.map((field) => escape(row[field])).join(',')
  )].join('\r\n') + '\r\n';
  if (typeof module !== 'undefined' && module.exports) module.exports = traceCsv;
  else root.traceCsv = traceCsv;
})(typeof window !== 'undefined' ? window : globalThis);
