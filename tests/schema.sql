--
-- PostgreSQL database dump
--

\restrict H0Acxeke9Js6dn4gdnkLynYnOqhZi6kSiHhEkFmTLWKI1hR2WQipncpU3u7YTwL

-- Dumped from database version 16.16 (Debian 16.16-1.pgdg12+1)
-- Dumped by pg_dump version 16.16 (Debian 16.16-1.pgdg12+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;


--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: channels; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.channels (
    id integer NOT NULL,
    contact_id integer NOT NULL,
    channel character varying(32) NOT NULL,
    identifier text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: channels_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.channels_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: channels_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.channels_id_seq OWNED BY public.channels.id;


--
-- Name: contacts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contacts (
    id integer NOT NULL,
    name text,
    email text,
    instagram_handle character varying(255),
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    last_interaction_at timestamp with time zone,
    detected_status character varying(32) DEFAULT 'active'::character varying,
    followup_status character varying(32) DEFAULT 'active'::character varying,
    followup_note text,
    next_followup_at date,
    tags text[] DEFAULT '{}'::text[],
    is_ignored boolean DEFAULT false
);


--
-- Name: contacts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.contacts_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: contacts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.contacts_id_seq OWNED BY public.contacts.id;


--
-- Name: followup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.followup (
    id integer NOT NULL,
    contact_id integer NOT NULL,
    thread_key character varying(255) NOT NULL,
    status character varying(32) DEFAULT 'to_check'::character varying NOT NULL,
    snoozed_until timestamp with time zone,
    reason text,
    suggested_action text,
    source_signature character varying(255),
    evaluated_at timestamp with time zone,
    decided_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: followup_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.followup_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: followup_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.followup_id_seq OWNED BY public.followup.id;


--
-- Name: ignored_duplicate_pairs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ignored_duplicate_pairs (
    id integer NOT NULL,
    contact_id_a integer NOT NULL,
    contact_id_b integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_ordered_pair CHECK ((contact_id_a < contact_id_b))
);


--
-- Name: ignored_duplicate_pairs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ignored_duplicate_pairs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ignored_duplicate_pairs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ignored_duplicate_pairs_id_seq OWNED BY public.ignored_duplicate_pairs.id;


--
-- Name: messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.messages (
    id integer NOT NULL,
    contact_id integer,
    channel character varying(50) NOT NULL,
    external_id character varying(255) NOT NULL,
    thread_id character varying(255),
    sender text NOT NULL,
    recipient text,
    subject text,
    raw_payload jsonb NOT NULL,
    cleaned_content text,
    direction character varying(20),
    sent_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    identity_id integer,
    CONSTRAINT messages_direction_check CHECK (((direction)::text = ANY (ARRAY[('inbound'::character varying)::text, ('outbound'::character varying)::text])))
);


--
-- Name: messages_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.messages_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: messages_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.messages_id_seq OWNED BY public.messages.id;


--
-- Name: threads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.threads (
    id integer NOT NULL,
    contact_id integer NOT NULL,
    thread_key character varying(255) NOT NULL,
    summary text NOT NULL,
    categories text[] DEFAULT '{}'::text[] NOT NULL,
    message_count integer DEFAULT 0 NOT NULL,
    last_message_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    last_synced_message_id integer,
    llm_model character varying(120),
    last_synced_at timestamp with time zone
);


--
-- Name: threads_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.threads_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: threads_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.threads_id_seq OWNED BY public.threads.id;


--
-- Name: channels id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.channels ALTER COLUMN id SET DEFAULT nextval('public.channels_id_seq'::regclass);


--
-- Name: contacts id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts ALTER COLUMN id SET DEFAULT nextval('public.contacts_id_seq'::regclass);


--
-- Name: followup id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.followup ALTER COLUMN id SET DEFAULT nextval('public.followup_id_seq'::regclass);


--
-- Name: ignored_duplicate_pairs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ignored_duplicate_pairs ALTER COLUMN id SET DEFAULT nextval('public.ignored_duplicate_pairs_id_seq'::regclass);


--
-- Name: messages id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages ALTER COLUMN id SET DEFAULT nextval('public.messages_id_seq'::regclass);


--
-- Name: threads id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.threads ALTER COLUMN id SET DEFAULT nextval('public.threads_id_seq'::regclass);


--
-- Name: channels contact_identities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.channels
    ADD CONSTRAINT contact_identities_pkey PRIMARY KEY (id);


--
-- Name: contacts contacts_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_email_key UNIQUE (email);


--
-- Name: contacts contacts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contacts
    ADD CONSTRAINT contacts_pkey PRIMARY KEY (id);


--
-- Name: followup followup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.followup
    ADD CONSTRAINT followup_pkey PRIMARY KEY (id);


--
-- Name: ignored_duplicate_pairs ignored_duplicate_pairs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ignored_duplicate_pairs
    ADD CONSTRAINT ignored_duplicate_pairs_pkey PRIMARY KEY (id);


--
-- Name: messages messages_external_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_external_id_key UNIQUE (external_id);


--
-- Name: messages messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_pkey PRIMARY KEY (id);


--
-- Name: threads threads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.threads
    ADD CONSTRAINT threads_pkey PRIMARY KEY (id);


--
-- Name: channels uq_channels_channel_identifier; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.channels
    ADD CONSTRAINT uq_channels_channel_identifier UNIQUE (channel, identifier);


--
-- Name: followup uq_followup_contact_thread; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.followup
    ADD CONSTRAINT uq_followup_contact_thread UNIQUE (contact_id, thread_key);


--
-- Name: ignored_duplicate_pairs uq_ignored_pair; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ignored_duplicate_pairs
    ADD CONSTRAINT uq_ignored_pair UNIQUE (contact_id_a, contact_id_b);


--
-- Name: threads uq_threads_contact_thread; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.threads
    ADD CONSTRAINT uq_threads_contact_thread UNIQUE (contact_id, thread_key);


--
-- Name: idx_channels_contact_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_channels_contact_id ON public.channels USING btree (contact_id);


--
-- Name: idx_followup_contact_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_followup_contact_id ON public.followup USING btree (contact_id);


--
-- Name: idx_followup_status_snooze; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_followup_status_snooze ON public.followup USING btree (status, snoozed_until);


--
-- Name: idx_messages_channel; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_messages_channel ON public.messages USING btree (channel);


--
-- Name: idx_messages_contact_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_messages_contact_id ON public.messages USING btree (contact_id);


--
-- Name: idx_messages_identity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_messages_identity_id ON public.messages USING btree (identity_id);


--
-- Name: idx_messages_thread_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_messages_thread_id ON public.messages USING btree (thread_id);


--
-- Name: idx_threads_categories_gin; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_threads_categories_gin ON public.threads USING gin (categories);


--
-- Name: idx_threads_contact_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_threads_contact_id ON public.threads USING btree (contact_id);


--
-- Name: idx_threads_last_synced_msg_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_threads_last_synced_msg_id ON public.threads USING btree (contact_id, thread_key, last_synced_message_id);


--
-- Name: channels contact_identities_contact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.channels
    ADD CONSTRAINT contact_identities_contact_id_fkey FOREIGN KEY (contact_id) REFERENCES public.contacts(id) ON DELETE CASCADE;


--
-- Name: followup followup_contact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.followup
    ADD CONSTRAINT followup_contact_id_fkey FOREIGN KEY (contact_id) REFERENCES public.contacts(id) ON DELETE CASCADE;


--
-- Name: ignored_duplicate_pairs ignored_duplicate_pairs_contact_id_a_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ignored_duplicate_pairs
    ADD CONSTRAINT ignored_duplicate_pairs_contact_id_a_fkey FOREIGN KEY (contact_id_a) REFERENCES public.contacts(id) ON DELETE CASCADE;


--
-- Name: ignored_duplicate_pairs ignored_duplicate_pairs_contact_id_b_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ignored_duplicate_pairs
    ADD CONSTRAINT ignored_duplicate_pairs_contact_id_b_fkey FOREIGN KEY (contact_id_b) REFERENCES public.contacts(id) ON DELETE CASCADE;


--
-- Name: messages messages_contact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_contact_id_fkey FOREIGN KEY (contact_id) REFERENCES public.contacts(id) ON DELETE SET NULL;


--
-- Name: messages messages_identity_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.messages
    ADD CONSTRAINT messages_identity_id_fkey FOREIGN KEY (identity_id) REFERENCES public.channels(id) ON DELETE SET NULL;


--
-- Name: threads threads_contact_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.threads
    ADD CONSTRAINT threads_contact_id_fkey FOREIGN KEY (contact_id) REFERENCES public.contacts(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

\unrestrict H0Acxeke9Js6dn4gdnkLynYnOqhZi6kSiHhEkFmTLWKI1hR2WQipncpU3u7YTwL

