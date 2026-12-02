-- MySQL 8. Select the target database before running this script.

CREATE TABLE IF NOT EXISTS agent_logs (
	id INTEGER NOT NULL AUTO_INCREMENT,
	user_query LONGTEXT NOT NULL,
	tools_called_json JSON NOT NULL,
	response_text LONGTEXT NOT NULL,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (id)
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS companies (
	cik VARCHAR(10) NOT NULL,
	ticker VARCHAR(32) NOT NULL,
	name VARCHAR(300) NOT NULL,
	updated_at DATETIME NOT NULL,
	PRIMARY KEY (cik),
	INDEX ix_companies_ticker (ticker)
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS stock_snapshots (
	id INTEGER NOT NULL AUTO_INCREMENT,
	ticker VARCHAR(32) NOT NULL,
	price DOUBLE NOT NULL,
	change_abs DOUBLE,
	change_pct DOUBLE,
	volume BIGINT,
	market_cap BIGINT,
	currency VARCHAR(16),
	as_of_utc DATETIME(6) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (ticker, as_of_utc)
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS filings (
	filing_id VARCHAR(96) NOT NULL,
	cik VARCHAR(10) NOT NULL,
	form VARCHAR(16) NOT NULL,
	fiscal_year VARCHAR(16) NOT NULL,
	fiscal_period_end DATE NOT NULL,
	filing_date DATE NOT NULL,
	accession_number VARCHAR(24) NOT NULL,
	source_url TEXT NOT NULL,
	index_url TEXT NOT NULL,
	raw_sha256 VARCHAR(64),
	extraction_status VARCHAR(32) NOT NULL,
	extraction_method VARCHAR(64) NOT NULL,
	section_chars INTEGER NOT NULL,
	n_paragraphs INTEGER NOT NULL,
	warnings_json JSON NOT NULL,
	details_json JSON NOT NULL,
	revision VARCHAR(64) NOT NULL,
	retrieved_at DATETIME NOT NULL,
	PRIMARY KEY (filing_id),
	FOREIGN KEY(cik) REFERENCES companies (cik),
	UNIQUE (accession_number),
	INDEX ix_filings_cik_date (cik, filing_date)
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS filing_documents (
    filing_id VARCHAR(96) NOT NULL,
    raw_gzip LONGBLOB NOT NULL,
    raw_sha256 VARCHAR(64) NOT NULL,
    index_version INTEGER NOT NULL,
    passage_count INTEGER NOT NULL,
    PRIMARY KEY (filing_id),
    FOREIGN KEY (filing_id) REFERENCES filings (filing_id) ON DELETE CASCADE
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS filing_passages (
    filing_id VARCHAR(96) NOT NULL,
    passage_id VARCHAR(120) NOT NULL,
    position INTEGER NOT NULL,
    section VARCHAR(255) NOT NULL,
    text LONGTEXT NOT NULL,
    PRIMARY KEY (filing_id, passage_id),
    UNIQUE (filing_id, position),
    FOREIGN KEY (filing_id) REFERENCES filing_documents (filing_id) ON DELETE CASCADE
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS comparisons (
	comparison_id VARCHAR(64) NOT NULL,
	old_filing_id VARCHAR(96) NOT NULL,
	new_filing_id VARCHAR(96) NOT NULL,
	method VARCHAR(32) NOT NULL,
	threshold DOUBLE NOT NULL,
	minor_max DOUBLE NOT NULL,
	escalate_cues BOOL NOT NULL,
	counts_json JSON NOT NULL,
	settings_json JSON NOT NULL,
	created_at DATETIME NOT NULL,
	PRIMARY KEY (comparison_id),
	FOREIGN KEY(old_filing_id) REFERENCES filings (filing_id) ON DELETE CASCADE,
	FOREIGN KEY(new_filing_id) REFERENCES filings (filing_id) ON DELETE CASCADE
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS paragraphs (
	id VARCHAR(120) NOT NULL,
	filing_id VARCHAR(96) NOT NULL,
	para_order INTEGER NOT NULL,
	kind VARCHAR(16) NOT NULL,
	section_name LONGTEXT NOT NULL,
	heading LONGTEXT NOT NULL,
	text LONGTEXT NOT NULL,
	norm_text LONGTEXT NOT NULL,
	content_hash VARCHAR(64) NOT NULL,
	n_words INTEGER NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (filing_id, para_order),
	FOREIGN KEY(filing_id) REFERENCES filings (filing_id) ON DELETE CASCADE
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS change_rows (
	id INTEGER NOT NULL AUTO_INCREMENT,
	comparison_id VARCHAR(64) NOT NULL,
	rank_num INTEGER NOT NULL,
	label VARCHAR(64) NOT NULL,
	priority DOUBLE NOT NULL,
	similarity DOUBLE,
	change_ratio DOUBLE,
	number_cue TEXT NOT NULL,
	negation_cue TEXT NOT NULL,
	ambiguous BOOL NOT NULL,
	reason LONGTEXT NOT NULL,
	old_paragraph_id VARCHAR(120),
	new_paragraph_id VARCHAR(120),
	nearest_id VARCHAR(120),
	nearest_similarity DOUBLE,
	PRIMARY KEY (id),
	UNIQUE (comparison_id, rank_num),
	FOREIGN KEY(comparison_id) REFERENCES comparisons (comparison_id) ON DELETE CASCADE,
	FOREIGN KEY(old_paragraph_id) REFERENCES paragraphs (id),
	FOREIGN KEY(new_paragraph_id) REFERENCES paragraphs (id)
)ENGINE=InnoDB CHARSET=utf8mb4;
