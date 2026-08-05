'use strict';

const mysql = require('mysql2/promise');
const catalyst = require('zcatalyst-sdk-node');

async function runQueriesAndCache(app) {
    const host = process.env.DB_HOST || 'ksp-crime-db-instance.cng002wykxbp.ap-south-1.rds.amazonaws.com';
    const user = process.env.DB_USER || 'admin';
    const password = process.env.DB_PASSWORD || 'Bingo*On*Zepto*53';
    const database = process.env.DB_NAME || 'ksp_crime_db';
    const port = parseInt(process.env.DB_PORT || '3306', 10);

    const connection = await mysql.createConnection({
        host,
        user,
        password,
        database,
        port,
        connectTimeout: 10000
    });

    try {
        // 1. Monthly Trends
        const [monthly] = await connection.execute(`
            SELECT DATE_FORMAT(CrimeRegisteredDate, '%Y-%m') AS month, COUNT(*) AS count
            FROM CaseMaster
            WHERE CrimeRegisteredDate >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH)
            GROUP BY month
            ORDER BY month ASC
        `);

        // 2. Crime Type Distribution
        const [crimeType] = await connection.execute(`
            SELECT csh.CrimeHeadName AS crime_type, COUNT(*) AS count
            FROM CaseMaster cm
            JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
            GROUP BY csh.CrimeHeadName
            ORDER BY count DESC
        `);

        // 3. Station Case Volume
        const [stations] = await connection.execute(`
            SELECT u.UnitID AS unit_id, u.UnitName AS station, COUNT(*) AS count
            FROM CaseMaster cm
            JOIN Unit u ON u.UnitID = cm.PoliceStationID
            GROUP BY u.UnitID, u.UnitName
            ORDER BY count DESC
            LIMIT 10
        `);

        // 4. Status Breakdown
        const [statusBreakdown] = await connection.execute(`
            SELECT csm.CaseStatusName AS status, COUNT(*) AS count
            FROM CaseMaster cm
            JOIN CaseStatusMaster csm ON csm.CaseStatusID = cm.CaseStatusID
            GROUP BY csm.CaseStatusName
            ORDER BY count DESC
        `);

        // 5. MO Clusters
        const [moClusters] = await connection.execute(`
            SELECT csh.CrimeHeadName AS crime_type, u.UnitName AS station, COUNT(*) AS count
            FROM CaseMaster cm
            JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
            JOIN Unit u ON u.UnitID = cm.PoliceStationID
            GROUP BY csh.CrimeHeadName, u.UnitName
            HAVING count >= 2
            ORDER BY count DESC
        `);

        // 6. Seasonal Patterns
        const [seasonal] = await connection.execute(`
            SELECT MONTH(CrimeRegisteredDate) AS month_num,
                   MONTHNAME(CrimeRegisteredDate) AS month_name,
                   COUNT(*) AS count
            FROM CaseMaster
            GROUP BY month_num, month_name
            ORDER BY month_num ASC
        `);

        const compiledPayload = {
            monthly,
            crime_type: crimeType,
            stations,
            status_breakdown: statusBreakdown,
            mo_clusters: moClusters,
            seasonal,
            updated_at: new Date().toISOString()
        };

        const payloadStr = JSON.stringify(compiledPayload);

        // Store into Catalyst Cache segment (CACHE_SEGMENT_PRECOMPUTE)
        try {
            const segId = process.env.CACHE_SEGMENT_PRECOMPUTE || '50009000000018019';
            const cacheSegment = app.cache().segment(segId);
            await cacheSegment.put('analytics_dashboard_data', payloadStr, 12);
        } catch (cacheErr) {
            const defaultSegment = app.cache().segment();
            await defaultSegment.put('analytics_dashboard_data', payloadStr, 12);
        }

        return compiledPayload;
    } finally {
        await connection.end();
    }
}

module.exports = (req, res) => {
    const app = catalyst.initialize(req);

    runQueriesAndCache(app)
        .then(payload => {
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
                status: 'success',
                message: 'Analytics pre-computed and stored in Catalyst Cache successfully.',
                timestamp: payload.updated_at
            }));
        })
        .catch(err => {
            res.writeHead(500, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
                status: 'error',
                message: err.message
            }));
        });
};
