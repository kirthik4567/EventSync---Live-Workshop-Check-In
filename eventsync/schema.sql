-- EventSync schema (SQLite). Auto-created by the app via SQLAlchemy; kept here for the report/ER diagram.
CREATE TABLE user (
	id INTEGER NOT NULL, 
	username VARCHAR(30) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_user_role CHECK (role IN ('participant','volunteer','organizer')), 
	UNIQUE (username)
);

CREATE TABLE event (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	event_date DATE NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE event_session (
	id INTEGER NOT NULL, 
	event_id INTEGER NOT NULL, 
	title VARCHAR(100) NOT NULL, 
	starts_at DATETIME NOT NULL, 
	capacity INTEGER NOT NULL, 
	checked_in_count INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_capacity_pos CHECK (capacity > 0), 
	CONSTRAINT ck_count_range CHECK (checked_in_count >= 0 AND checked_in_count <= capacity), 
	FOREIGN KEY(event_id) REFERENCES event (id)
);

CREATE TABLE audit_entry (
	id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	actor_id INTEGER, 
	actor_name VARCHAR(30) NOT NULL, 
	action VARCHAR(40) NOT NULL, 
	entity VARCHAR(40) NOT NULL, 
	entity_id INTEGER, 
	old_state VARCHAR(60), 
	new_state VARCHAR(60), 
	result VARCHAR(30) NOT NULL, 
	detail VARCHAR(200), 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES user (id)
);

CREATE INDEX ix_audit_entry_created_at ON audit_entry (created_at);

CREATE TABLE registration (
	id INTEGER NOT NULL, 
	user_id INTEGER NOT NULL, 
	session_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_registration UNIQUE (user_id, session_id), 
	FOREIGN KEY(user_id) REFERENCES user (id), 
	FOREIGN KEY(session_id) REFERENCES event_session (id)
);

CREATE TABLE participant_code (
	id INTEGER NOT NULL, 
	registration_id INTEGER NOT NULL, 
	code VARCHAR(12) NOT NULL, 
	issued_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	revoked BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(registration_id) REFERENCES registration (id), 
	UNIQUE (code)
);

CREATE TABLE checkin (
	id INTEGER NOT NULL, 
	registration_id INTEGER NOT NULL, 
	code_id INTEGER NOT NULL, 
	session_id INTEGER NOT NULL, 
	volunteer_id INTEGER NOT NULL, 
	checked_in_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (registration_id), 
	FOREIGN KEY(registration_id) REFERENCES registration (id), 
	FOREIGN KEY(code_id) REFERENCES participant_code (id), 
	FOREIGN KEY(session_id) REFERENCES event_session (id), 
	FOREIGN KEY(volunteer_id) REFERENCES user (id)
);
