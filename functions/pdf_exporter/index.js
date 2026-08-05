'use strict';

const PDFDocument = require('pdfkit');

function buildPdf(data, callback) {
    const doc = new PDFDocument({ margin: 36 });
    const buffers = [];

    doc.on('data', buffers.push.bind(buffers));
    doc.on('end', () => {
        const pdfData = Buffer.concat(buffers);
        callback(null, pdfData);
    });

    const officerName = data.officer_name || 'Officer';
    const badgeNumber = data.badge_number || '';
    const title = data.title || 'Case Report Export';
    const messages = data.messages || [];

    // Header Title
    doc.fillColor('#cc785c')
       .fontSize(18)
       .font('Helvetica-Bold')
       .text('KSP Crime Intelligence', { align: 'left' });

    doc.moveDown(0.2);

    // Meta details
    doc.fillColor('#666666')
       .fontSize(9)
       .font('Helvetica')
       .text(`Officer: ${officerName} (${badgeNumber}) | Session: ${title}`);
    
    doc.text(`Exported: ${new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })}`);

    doc.moveDown(0.5);

    // Horizontal Rule
    doc.strokeColor('#cc785c')
       .lineWidth(1)
       .moveTo(36, doc.y)
       .lineTo(576, doc.y)
       .stroke();

    doc.moveDown(0.8);

    // Render Messages
    for (const msg of messages) {
        if (msg.role === 'user') {
            doc.fillColor('#646464')
               .fontSize(8)
               .font('Helvetica-Bold')
               .text('OFFICER:');

            doc.fillColor('#1e1e1e')
               .fontSize(10)
               .font('Helvetica')
               .text(msg.content || '', { indent: 10 });
        } else {
            doc.fillColor('#646464')
               .fontSize(8)
               .font('Helvetica-Bold')
               .text('ASSISTANT:');

            doc.fillColor('#1e1e1e')
               .fontSize(10)
               .font('Helvetica')
               .text(msg.content || '', { indent: 10 });

            // Table rendering if present
            if (msg.table_data && Array.isArray(msg.table_data) && msg.table_data.length > 0) {
                doc.moveDown(0.4);
                const cols = Object.keys(msg.table_data[0]).slice(0, 5);
                
                doc.fillColor('#cc785c')
                   .fontSize(8)
                   .font('Helvetica-Bold')
                   .text(`Table Snapshot: ${cols.join(' | ')}`, { indent: 15 });

                for (const row of msg.table_data.slice(0, 20)) {
                    const rowText = cols.map(c => String(row[c] || '').slice(0, 25)).join(' | ');
                    doc.fillColor('#333333')
                       .fontSize(8)
                       .font('Helvetica')
                       .text(rowText, { indent: 20 });
                }
            }
        }
        doc.moveDown(0.8);
    }

    doc.end();
}

module.exports = (req, res) => {
    if (req.method === 'POST') {
        let body = '';
        req.on('data', chunk => {
            body += chunk.toString();
        });

        req.on('end', () => {
            try {
                const data = JSON.parse(body || '{}');
                buildPdf(data, (err, pdfBuffer) => {
                    if (err) {
                        res.writeHead(500, { 'Content-Type': 'application/json' });
                        res.end(JSON.stringify({ error: err.message }));
                        return;
                    }
                    res.writeHead(200, {
                        'Content-Type': 'application/pdf',
                        'Content-Disposition': 'attachment; filename="KSP-Export.pdf"',
                        'Content-Length': pdfBuffer.length
                    });
                    res.end(pdfBuffer);
                });
            } catch (e) {
                res.writeHead(400, { 'Content-Type': 'application/json' });
                res.end(JSON.stringify({ error: 'Invalid JSON payload' }));
            }
        });
    } else {
        res.writeHead(200, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ status: 'ok', service: 'KSP PDF Exporter Serverless Function' }));
    }
};
