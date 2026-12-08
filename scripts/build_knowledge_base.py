"""Build the 11 curated domain knowledge base JSON files in knowledge_base/."""

from __future__ import annotations

import json
from pathlib import Path

KB_DIR = Path(__file__).resolve().parents[1] / "knowledge_base"
KB_DIR.mkdir(parents=True, exist_ok=True)


CATEGORIES = {
    "website_development": {
        "category": "website_development",
        "label": "Website Development",
        "keywords": [
            "website", "web app", "landing page", "homepage", "cafe", "restaurant",
            "portfolio", "menu", "booking", "reservation", "wordpress", "shopify",
            "e-commerce", "ecommerce", "responsive", "mobile friendly", "seo",
            "domain", "hosting", "cms", "blog", "contact form", "pages"
        ],
        "common_dimensions": [
            "project_objectives", "functional_requirements", "deliverables_acceptance",
            "constraints_responsibilities", "timeline", "budget", "design_preferences"
        ],
        "important_decisions": [
            {
                "id": "web_pages",
                "title": "Exact page list and site structure",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["page", "pages", "home", "about", "contact", "sitemap", "sections"],
                "question": "Which exact pages or sections should be included in the website (e.g., Home, Menu, Reservations, About, Contact)?",
                "simple_question": "What pages should your website have (for example: Home, Menu, Contact)?",
                "reason": "Page count directly determines design, development effort, and acceptance scope.",
                "options": ["1-page site", "3-5 core pages", "5+ pages with subpages", "To be decided together"]
            },
            {
                "id": "web_content_ownership",
                "title": "Content ownership (copy, photos, brand assets)",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["provide content", "copywriting", "photos", "images", "brand assets", "we will provide", "text ready"],
                "question": "Who will provide the final text copy, photography, logo, and brand assets, and when will they be ready?",
                "simple_question": "Will you provide the photos, text, and logo, or should the freelancer create them?",
                "reason": "Missing content is the most common cause of website delivery delays.",
                "options": ["Customer provides all content", "Freelancer writes/sources content", "Shared responsibility", "Not sure yet"]
            },
            {
                "id": "web_deadline",
                "title": "Exact target launch date",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["by ", "deadline", "launch date", "weeks", "days", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "2026", "2027"],
                "question": "What is the exact target launch date or milestone schedule?",
                "simple_question": "By what exact date do you need the website live?",
                "reason": "Vague phrases like 'ASAP' cannot be scheduled or verified against dependencies.",
                "options": ["Within 2 weeks", "Within 1 month", "Within 2-3 months", "Flexible — need estimate"]
            },
            {
                "id": "web_budget",
                "title": "Approved budget range",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "rs", "eur", "£", "€", "₹", "cost", "price"],
                "question": "What is the target budget range or pricing structure for this project?",
                "simple_question": "What budget range do you have in mind for this website?",
                "reason": "Budget determines whether custom engineering, templates, or third-party tools are feasible.",
                "options": ["Under $1,000", "$1,000 - $3,000", "$3,000 - $7,500", "Need a quote based on scope"]
            },
            {
                "id": "web_booking_workflow",
                "title": "Reservation / booking approval workflow",
                "dimension": "functional_requirements",
                "critical": True,
                "trigger_keywords": ["reserve", "reservation", "book", "booking", "appointment", "table"],
                "patterns": ["instant confirmation", "staff approval", "manual approval", "auto-confirm", "email notification", "opentable", "calendly"],
                "question": "Should table reservations be confirmed instantly or require manual approval by staff?",
                "simple_question": "When a customer requests a reservation, should it confirm right away or wait for your staff to approve it?",
                "reason": "The confirmation workflow dictates whether a simple inquiry form, calendar tool, or live capacity system is needed.",
                "options": ["Instant automatic confirmation", "Staff approves manually", "Link to existing booking tool", "Not sure — recommend best option"]
            },
            {
                "id": "web_menu_updates",
                "title": "Menu / content update ownership",
                "dimension": "functional_requirements",
                "critical": False,
                "trigger_keywords": ["menu", "catalog", "products", "listings", "blog"],
                "patterns": ["cms", "edit myself", "self-editable", "pdf menu", "static menu", "admin panel"],
                "question": "Do you need to edit the menu or content yourself via a CMS, or will updates be infrequent?",
                "simple_question": "Do you want to change menu items and prices yourself anytime, or will it rarely change?",
                "reason": "Self-editing requires a content management system rather than static pages.",
                "options": ["Yes, easy self-editing needed", "No, static / rare updates", "Upload a PDF menu", "Not sure"]
            },
            {
                "id": "web_hosting_domain",
                "title": "Domain name and hosting responsibility",
                "dimension": "constraints_responsibilities",
                "critical": False,
                "patterns": ["domain", "hosting", "vercel", "netlify", "aws", "godaddy", "cloudflare", "server"],
                "question": "Do you already own a domain and hosting account, or should deployment setup be included?",
                "simple_question": "Do you already have a website address (domain) and hosting, or do you need help setting them up?",
                "reason": "Clarifies recurring hosting costs and launch handover responsibilities.",
                "options": ["Already have domain & hosting", "Have domain only", "Need help setting up both", "Not sure"]
            },
            {
                "id": "web_acceptance",
                "title": "Acceptance criteria and definition of done",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["acceptance criteria", "definition of done", "sign-off", "sign off", "lighthouse", "wcag", "browser support", "tested on"],
                "question": "What criteria will confirm the website is complete and ready for final sign-off (e.g., mobile testing, speed targets, revision rounds)?",
                "simple_question": "How will you decide that the finished website is ready to approve and launch?",
                "reason": "Clear acceptance criteria prevent end-of-project disputes over completion.",
                "options": ["Works on mobile & desktop + 2 revision rounds", "Specific speed/accessibility checklist", "Walkthrough demo approval", "Let freelancer propose standard criteria"]
            },
            {
                "id": "web_design_refs",
                "title": "Concrete visual references and brand guidelines",
                "dimension": "design_preferences",
                "critical": False,
                "patterns": ["brand guide", "figma", "color palette", "colours", "colors", "reference site", "inspiration", "font"],
                "question": "Can you share 2-3 reference websites or brand guidelines (colours, fonts, tone) that represent your desired look?",
                "simple_question": "Are there 2 or 3 websites whose look and feel you really like?",
                "reason": "Translates subjective words like 'modern' or 'premium' into concrete visual direction.",
                "options": ["Will share reference links", "Have brand guidelines ready", "Need freelancer to propose concepts", "Open to suggestions"]
            }
        ],
        "ambiguity_examples": ["modern", "premium", "simple", "clean", "sleek", "asap", "fast", "user-friendly", "professional", "nice", "intuitive", "responsive everywhere", "best practices"],
        "common_contradictions": [
            "Launch deadline occurs before customer content or brand assets are delivered",
            "Request asks for 'no online payments' while also mentioning 'checkout' or 'paid bookings'",
            "Tight low budget combined with complex custom integrations"
        ],
        "acceptance_guidance": [
            "Responsive layout verified on mobile (375px), tablet (768px), and desktop (1440px)",
            "All confirmed interactive flows tested end-to-end without console errors",
            "WCAG 2.1 AA baseline contrast, keyboard navigation, and accessible form labels",
            "Agreed number of revision rounds before final deployment"
        ],
        "typical_dependencies": [
            "Final copy and photography must be supplied before final page assembly",
            "Domain DNS access is required before production SSL launch",
            "Design direction approval is required before full frontend implementation"
        ]
    },
    "mobile_app_development": {
        "category": "mobile_app_development",
        "label": "Mobile Application Development",
        "keywords": ["mobile app", "ios", "android", "flutter", "react native", "app store", "play store", "push notification", "offline mode", "swift", "kotlin", "phone app"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "mob_platforms",
                "title": "Target mobile platforms (iOS, Android, or both)",
                "dimension": "functional_requirements",
                "critical": True,
                "patterns": ["ios", "android", "both platforms", "cross-platform", "flutter", "react native", "iphone"],
                "question": "Should the mobile app launch on iOS, Android, or both platforms?",
                "simple_question": "Does your app need to work on iPhones, Android phones, or both?",
                "reason": "Platform scope controls framework selection, testing devices, and store submission effort.",
                "options": ["iOS and Android", "iOS only", "Android only", "Start with one, expand later"]
            },
            {
                "id": "mob_auth",
                "title": "User accounts and sign-in requirements",
                "dimension": "functional_requirements",
                "critical": True,
                "patterns": ["login", "sign in", "account", "authentication", "guest mode", "no account", "otp", "google login"],
                "question": "Do users need to create accounts to use the app, and which sign-in methods are required?",
                "simple_question": "Should users create an account before using the app, or can they use it without logging in?",
                "reason": "Authentication impacts backend data model, privacy disclosures, and app store review.",
                "options": ["Email & password", "Phone OTP / Social sign-in", "No account needed", "Optional account"]
            },
            {
                "id": "mob_store",
                "title": "App Store / Play Store publishing accounts",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["app store", "play store", "apple developer", "google play", "store submission", "testflight"],
                "question": "Who owns the Apple Developer and Google Play publisher accounts and handles store submission?",
                "simple_question": "Will the app be published under your own Apple/Google developer account?",
                "reason": "Store account verification and review can add 1-2 weeks to launch timelines.",
                "options": ["Customer has accounts", "Customer will register accounts", "Internal / beta distribution only", "Need guidance"]
            },
            {
                "id": "mob_deadline",
                "title": "Target release date and beta schedule",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "release date", "weeks", "months", "by ", "2026", "2027"],
                "question": "What is the target date for beta testing and public app release?",
                "simple_question": "When do you want to test the first version and launch the app?",
                "reason": "Mobile builds require explicit time for store review and device QA.",
                "options": ["4-6 weeks (MVP)", "2-3 months", "3-6 months", "Flexible"]
            },
            {
                "id": "mob_budget",
                "title": "Development and infrastructure budget",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "rs", "eur", "£", "€", "₹"],
                "question": "What is the approved budget range for app development and ongoing backend hosting?",
                "simple_question": "What budget range are you planning for building the app?",
                "reason": "Budget governs whether native, cross-platform, or MVP phasing is appropriate.",
                "options": ["$2,000 - $5,000", "$5,000 - $15,000", "$15,000+", "Need phased estimate"]
            },
            {
                "id": "mob_acceptance",
                "title": "Device support and acceptance criteria",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["acceptance", "supported devices", "os version", "sign-off", "crash-free"],
                "question": "Which OS versions and acceptance checks define a ready-to-launch build?",
                "simple_question": "How will we verify the app is complete and ready to release?",
                "reason": "Establishes objective QA boundaries before final sign-off.",
                "options": ["Latest 2 iOS/Android versions via TestFlight/APK", "Full store approval", "Agreed feature demo checklist"]
            }
        ],
        "ambiguity_examples": ["seamless", "fast", "native feel", "modern", "like uber", "asap", "scalable", "intuitive"],
        "common_contradictions": ["Offline-first requirement paired with real-time live inventory without sync rules"],
        "acceptance_guidance": ["Tested on physical iOS and Android devices", "Store compliance metadata and privacy policy verified"],
        "typical_dependencies": ["Backend API schema must stabilize before mobile integration", "Developer store accounts must be approved before release"]
    },
    "ui_ux_design": {
        "category": "ui_ux_design",
        "label": "UI/UX Design",
        "keywords": ["ui/ux", "ui ux", "figma", "wireframe", "prototype", "user flow", "design system", "mockup", "usability", "screens", "redesign"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "ux_screens",
                "title": "Exact screen count and user flows",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["screens", "flows", "wireframes", "pages", "views", "desktop and mobile"],
                "question": "How many key screens and user journeys need to be designed (including desktop and mobile breakpoints)?",
                "simple_question": "Which screens or user journeys do you want designed?",
                "reason": "Screen count and responsive variants drive total design hours.",
                "options": ["5-10 key screens", "10-20 screens", "Full product + design system", "Need UX scoping first"]
            },
            {
                "id": "ux_deliverables",
                "title": "Design handoff format and interactivity",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["figma", "xd", "sketch", "clickable prototype", "component library", "design tokens", "handoff"],
                "question": "What final design deliverables are expected (wireframes, high-fidelity Figma screens, clickable prototype, component library)?",
                "simple_question": "Do you need static screen designs, a clickable preview, or a developer-ready Figma kit?",
                "reason": "Distinguishes visual exploration from developer-ready design handoff.",
                "options": ["Figma screens + clickable prototype", "Wireframes + visual UI", "Full component library + handoff", "Not sure"]
            },
            {
                "id": "ux_brand",
                "title": "Existing brand guidelines and visual direction",
                "dimension": "design_preferences",
                "critical": False,
                "patterns": ["brand", "palette", "typography", "logo", "style guide", "references"],
                "question": "Do you have existing brand guidelines (logo, colors, typography), or should visual identity direction be explored?",
                "simple_question": "Do you already have brand colors, fonts, and a logo to follow?",
                "reason": "Avoids rework if brand rules already exist.",
                "options": ["Have full brand guide", "Have logo only", "Create fresh visual direction"]
            },
            {
                "id": "ux_timeline",
                "title": "Design review and final delivery dates",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "by ", "weeks", "days", "date"],
                "question": "When do you need wireframes for review and final designs handed off?",
                "simple_question": "By what date do you need the finished designs?",
                "reason": "Design requires scheduled feedback windows between wireframe and high-fidelity stages.",
                "options": ["1-2 weeks", "3-4 weeks", "1-2 months", "Flexible"]
            },
            {
                "id": "ux_budget",
                "title": "Design budget and revision rounds",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "revisions", "rounds"],
                "question": "What is the budget range and how many revision rounds should be included?",
                "simple_question": "What is your budget range and how many rounds of feedback do you expect?",
                "reason": "Defines scope boundaries for iterative visual refinements.",
                "options": ["Fixed budget + 2 revision rounds", "Hourly / milestone", "Need proposal"]
            }
        ],
        "ambiguity_examples": ["clean", "sleek", "intuitive", "delightful", "modern", "minimal", "world-class", "asap"],
        "common_contradictions": ["Asking for full developer implementation inside a UI/UX-only design budget"],
        "acceptance_guidance": ["Organized Figma file with named layers, states (empty/loading/error), and WCAG contrast check"],
        "typical_dependencies": ["Wireframe sign-off required before high-fidelity UI styling"]
    },
    "graphic_design": {
        "category": "graphic_design",
        "label": "Graphic Design",
        "keywords": ["poster", "flyer", "brochure", "banner", "social media post", "packaging", "pitch deck", "infographic", "print", "cmyk", "graphic design", "illustrations"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "gd_formats",
                "title": "Deliverable dimensions, count, and print/digital formats",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["a4", "cm", "px", "instagram", "print", "cmyk", "rgb", "pdf", "png", "bleed", "size"],
                "question": "How many graphics are needed, what exact dimensions are required, and are they for print (CMYK/bleed) or digital use?",
                "simple_question": "How many designs do you need, what sizes should they be, and will they be printed or posted online?",
                "reason": "Print vs digital formats require completely different color spaces, resolutions, and bleed margins.",
                "options": ["Digital only (PNG/SVG)", "Print-ready (CMYK PDF with bleed)", "Both print & digital", "Not sure"]
            },
            {
                "id": "gd_copy",
                "title": "Final text copy and imagery supply",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["copy", "text", "wording", "photos", "stock", "provided"],
                "question": "Is the exact text copy finalized, and who is responsible for stock photography licensing?",
                "simple_question": "Do you have the final wording and photos ready to include?",
                "reason": "Late copy changes force layout redesigns.",
                "options": ["Final text & photos ready", "Need stock images sourced", "Need copywriting help"]
            },
            {
                "id": "gd_source",
                "title": "Editable source files and usage rights",
                "dimension": "deliverables_acceptance",
                "critical": False,
                "patterns": ["source file", "ai", "psd", "canva", "figma", "editable"],
                "question": "Do you require editable source files (e.g., AI, PSD, Figma, Canva) in addition to final exports?",
                "simple_question": "Do you need editable files so you can tweak text later, or only final image/PDF exports?",
                "reason": "Source file delivery affects tooling choice and pricing.",
                "options": ["Final exports only", "Include editable source files", "Canva template"]
            },
            {
                "id": "gd_deadline",
                "title": "Exact delivery and print deadline",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "by ", "event date", "print date", "days", "weeks"],
                "question": "What is the exact deadline for first concepts and final print/publish files?",
                "simple_question": "When do you need the final graphics delivered?",
                "reason": "Print vendors often require files days before an event.",
                "options": ["Within 3-5 days", "Within 2 weeks", "Flexible"]
            },
            {
                "id": "gd_budget",
                "title": "Budget and revision limits",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "rs"],
                "question": "What is your budget range and expected number of concept/revision rounds?",
                "simple_question": "What budget do you have in mind for these graphics?",
                "reason": "Determines number of initial design directions.",
                "options": ["Under $300", "$300 - $1,000", "$1,000+", "Need quote"]
            }
        ],
        "ambiguity_examples": ["eye-catching", "pop", "premium", "vibrant", "classy", "modern", "asap"],
        "common_contradictions": ["Requesting print-ready output while providing only low-resolution screenshots"],
        "acceptance_guidance": ["Exact dimensions verified, spelling checked, proper color mode and export formats supplied"],
        "typical_dependencies": ["Final text copy required prior to layout completion"]
    },
    "logo_design": {
        "category": "logo_design",
        "label": "Logo Design",
        "keywords": ["logo", "brand mark", "monogram", "wordmark", "emblem", "brand identity", "favicon", "mascot"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "logo_style",
                "title": "Logo type and visual direction",
                "dimension": "design_preferences",
                "critical": True,
                "patterns": ["wordmark", "icon", "monogram", "emblem", "mascot", "minimalist", "vintage", "geometric", "colors"],
                "question": "What logo style fits your brand (wordmark, icon + text, monogram, emblem) and are there colors to use or avoid?",
                "simple_question": "Should the logo be text-only, an icon with text, or initials — and what colors do you prefer?",
                "reason": "Narrows creative exploration to relevant brand territories.",
                "options": ["Icon + text", "Text / wordmark only", "Monogram / initials", "Open to concepts"]
            },
            {
                "id": "logo_usage",
                "title": "Primary usage contexts and required variations",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["website", "signage", "merch", "embroidery", "favicon", "monochrome", "dark background", "vector", "svg"],
                "question": "Where will the logo be used (website, packaging, signage, merchandise), and do you need dark/light and icon-only variants?",
                "simple_question": "Where will you put the logo (website, shop sign, cups, social media)?",
                "reason": "Physical printing or tiny favicons constrain fine line detail and color gradients.",
                "options": ["Digital & social media", "Print, packaging & signage", "All of the above (full vector kit)"]
            },
            {
                "id": "logo_concepts",
                "title": "Number of initial concepts and revision rounds",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["concepts", "options", "revisions", "rounds"],
                "question": "How many initial logo concepts and revision rounds should be included?",
                "simple_question": "How many different logo ideas would you like to choose from initially?",
                "reason": "Prevents unbounded creative iterations.",
                "options": ["2 concepts + 2 revisions", "3 concepts + 3 revisions", "Full brand identity package"]
            },
            {
                "id": "logo_deadline",
                "title": "Target completion date",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "by ", "launch", "weeks", "days"],
                "question": "When do you need final logo vector files delivered?",
                "simple_question": "By what date do you need the finished logo?",
                "reason": "Allows time for concept exploration and feedback.",
                "options": ["1 week", "2-3 weeks", "Flexible"]
            },
            {
                "id": "logo_budget",
                "title": "Budget range",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "rs"],
                "question": "What budget range is allocated for the logo project?",
                "simple_question": "What is your budget range for this logo?",
                "reason": "Aligns scope between a standalone mark vs full brand guidelines.",
                "options": ["Under $500", "$500 - $1,500", "$1,500+", "Need quote"]
            }
        ],
        "ambiguity_examples": ["iconic", "timeless", "modern", "memorable", "luxury", "premium", "simple", "asap"],
        "common_contradictions": ["Asking for ultra-minimal flat logo while also requesting intricate 3D illustration"],
        "acceptance_guidance": ["Delivered in SVG, EPS/PDF vector, transparent PNG (light/dark/monochrome)"],
        "typical_dependencies": ["Brand name and tagline must be finalized before typography work"]
    },
    "video_editing": {
        "category": "video_editing",
        "label": "Video Editing",
        "keywords": ["video", "youtube", "reel", "reels", "tiktok", "shorts", "editing", "premiere", "after effects", "captions", "subtitles", "color grading", "footage", "b-roll"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "vid_length",
                "title": "Final video duration, count, and aspect ratio",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["minutes", "seconds", "16:9", "9:16", "vertical", "horizontal", "4k", "1080p", "reels", "shorts"],
                "question": "How many videos are needed, what is the target final length, and which aspect ratios/resolutions (e.g., 16:9 4K, 9:16 1080p)?",
                "simple_question": "How many videos do you need, how long should each be, and are they vertical (Reels/Shorts) or wide (YouTube)?",
                "reason": "Runtime and aspect ratio directly dictate editing and re-framing effort.",
                "options": ["Short vertical (<60s, 9:16)", "Standard YouTube (5-15m, 16:9)", "Multi-format package", "Other"]
            },
            {
                "id": "vid_footage",
                "title": "Raw footage volume and delivery method",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["raw footage", "drive", "dropbox", "hours of footage", "clips", "audio", "script"],
                "question": "How much raw footage will be provided, is it already recorded, and how will files be shared?",
                "simple_question": "Is the raw video already filmed, roughly how long is it, and how will you send it?",
                "reason": "Sorting hours of raw clips takes significantly more time than editing a scripted shoot.",
                "options": ["Already filmed (<30 min raw)", "Already filmed (1+ hour raw)", "Not filmed yet", "Using stock/screen recordings"]
            },
            {
                "id": "vid_extras",
                "title": "Motion graphics, captions, music licensing, and thumbnails",
                "dimension": "functional_requirements",
                "critical": False,
                "patterns": ["captions", "subtitles", "motion graphics", "music", "sfx", "sound effects", "thumbnail", "color grading"],
                "question": "Should editing include burned-in captions, licensed music/SFX, color grading, motion graphics, or thumbnails?",
                "simple_question": "Do you also need subtitles, background music, animations, or a thumbnail?",
                "reason": "Prevents unbudgeted motion-design or music-licensing expectations.",
                "options": ["Basic cut + music + captions", "Full motion graphics + color grading", "Cut only"]
            },
            {
                "id": "vid_deadline",
                "title": "First cut and final publish deadline",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "by ", "publish", "days", "weeks"],
                "question": "When do you need the first draft cut and final exported video?",
                "simple_question": "When do you want to publish the finished video?",
                "reason": "Rendering and revision cycles require scheduled lead time.",
                "options": ["Within 48-72 hours", "Within 1 week", "Recurring weekly schedule"]
            },
            {
                "id": "vid_budget",
                "title": "Per-video or project budget",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "per video"],
                "question": "What is the budget per video or for the full batch?",
                "simple_question": "What budget range are you targeting for the editing?",
                "reason": "Determines turnaround speed and motion graphics complexity.",
                "options": ["Under $200/video", "$200 - $600/video", "$600+/video", "Need quote"]
            }
        ],
        "ambiguity_examples": ["viral", "cinematic", "engaging", "high retention", "punchy", "like mrbeast", "asap"],
        "common_contradictions": ["24-hour delivery requested when raw footage has not yet been filmed"],
        "acceptance_guidance": ["Audio normalized (-14 LUFS web standard), no sync drift, spelling verified on captions, target format exported"],
        "typical_dependencies": ["Raw footage and music preferences required before rough cut begins"]
    },
    "content_creation": {
        "category": "content_creation",
        "label": "Content Creation",
        "keywords": ["blog post", "article", "copywriting", "content", "newsletter", "whitepaper", "ebook", "script", "case study", "social media captions", "ghostwriting"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "cc_volume",
                "title": "Exact piece count and word length",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["words", "articles", "posts", "pages", "scripts", "pieces"],
                "question": "How many content pieces are needed and what is the target word count per piece?",
                "simple_question": "How many articles or posts do you need, and roughly how long should each be?",
                "reason": "Volume and research depth define writing effort.",
                "options": ["Short posts (300-600 words)", "Standard articles (1,000-1,500 words)", "Long-form / whitepaper (2,500+ words)"]
            },
            {
                "id": "cc_audience",
                "title": "Target audience, tone of voice, and SEO keywords",
                "dimension": "design_preferences",
                "critical": True,
                "patterns": ["audience", "tone", "voice", "keywords", "seo", "b2b", "b2c", "formal", "casual"],
                "question": "Who is the target audience, what tone of voice should be used, and are SEO keywords already selected?",
                "simple_question": "Who will read this content and what style/tone fits your brand best?",
                "reason": "Aligns writing style and technical depth on the first draft.",
                "options": ["Professional / B2B", "Friendly / conversational", "Technical / expert", "Will share examples"]
            },
            {
                "id": "cc_deadline",
                "title": "Draft and final publication schedule",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "by ", "weekly", "monthly", "days"],
                "question": "What is the exact delivery schedule for drafts and final approved copy?",
                "simple_question": "When do you need the finished content?",
                "reason": "Sets realistic research and editorial review cadence.",
                "options": ["Within 1 week", "2-4 weeks", "Monthly retainer"]
            },
            {
                "id": "cc_budget",
                "title": "Content budget",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "per word", "per article"],
                "question": "What is the target budget for this content package?",
                "simple_question": "What budget do you have planned for the writing?",
                "reason": "Clarifies research, SME interviews, and revision scope.",
                "options": ["Fixed project fee", "Per-article rate", "Need quote"]
            }
        ],
        "ambiguity_examples": ["engaging", "compelling", "thought leadership", "viral", "high converting", "asap"],
        "common_contradictions": ["Requiring SME technical accuracy without providing subject-matter access or references"],
        "acceptance_guidance": ["Original human-reviewed copy, factual citations verified, agreed tone and word-count range met"],
        "typical_dependencies": ["Topic list and product facts needed before drafting"]
    },
    "digital_marketing": {
        "category": "digital_marketing",
        "label": "Digital Marketing",
        "keywords": ["marketing", "meta ads", "google ads", "facebook ads", "seo campaign", "lead generation", "ppc", "email marketing", "funnel", "roas", "social media management", "analytics"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "dm_channels",
                "title": "Target marketing channels and deliverables",
                "dimension": "functional_requirements",
                "critical": True,
                "patterns": ["google ads", "meta", "instagram", "linkedin", "seo", "email", "tiktok", "ppc"],
                "question": "Which specific marketing channels and campaign deliverables are in scope?",
                "simple_question": "Which platforms do you want to advertise or grow on (Google, Instagram, LinkedIn, Email)?",
                "reason": "Channel selection determines ad creative, tracking setup, and reporting workflow.",
                "options": ["Paid Ads (Meta/Google)", "Organic Social + Content", "SEO & Analytics", "Multi-channel"]
            },
            {
                "id": "dm_adspend",
                "title": "Ad spend vs management fee separation",
                "dimension": "budget",
                "critical": True,
                "patterns": ["ad spend", "media budget", "management fee", "budget", "$", "usd", "inr"],
                "question": "What is the monthly ad spend paid directly to platforms, separate from the freelancer management fee?",
                "simple_question": "How much will go directly toward ad spend versus the marketing service fee?",
                "reason": "Mixing ad spend and service fees is a frequent source of billing confusion.",
                "options": ["Separate ad spend + management fee", "Organic only (no ad spend)", "Need recommended budget split"]
            },
            {
                "id": "dm_kpis",
                "title": "Measurable KPIs and conversion tracking access",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["kpi", "leads", "roas", "ctr", "conversions", "pixel", "ga4", "google analytics"],
                "question": "Which concrete KPIs define success, and do you have GA4/Pixel/Ad Manager access ready?",
                "simple_question": "What result matters most (leads, sales, website visits) and do you have your ad accounts set up?",
                "reason": "Campaign optimization depends on properly configured conversion tracking.",
                "options": ["Qualified leads", "Online sales / ROAS", "Brand reach & traffic", "Need tracking setup too"]
            },
            {
                "id": "dm_timeline",
                "title": "Campaign launch date and duration",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["launch", "campaign duration", "months", "weeks", "by "],
                "question": "When should campaigns launch and what is the initial commitment period?",
                "simple_question": "When do you want the campaign to start and how long should it run?",
                "reason": "Ad algorithms and SEO need clear launch and optimization windows.",
                "options": ["1-month test campaign", "3-month growth sprint", "Specific event launch date"]
            }
        ],
        "ambiguity_examples": ["grow fast", "go viral", "more sales", "skyrocket", "best roi", "asap"],
        "common_contradictions": ["Demanding guaranteed viral growth or immediate #1 SEO rankings in one week"],
        "acceptance_guidance": ["Tracking pixels verified, campaign structure approved before spend, weekly transparent metric reporting"],
        "typical_dependencies": ["Ad account admin access and approved creatives required before launch"]
    },
    "software_development": {
        "category": "software_development",
        "label": "Software Development",
        "keywords": ["software", "saas", "api", "backend", "crm", "erp", "dashboard", "automation", "desktop app", "python", "node", "database", "integration", "portal", "microservices"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "sw_users_roles",
                "title": "User roles, permissions, and authentication",
                "dimension": "functional_requirements",
                "critical": True,
                "patterns": ["role", "admin", "rbac", "permissions", "sso", "login", "multi-tenant", "users"],
                "question": "What distinct user roles and permission boundaries must the software enforce?",
                "simple_question": "Who will use this software and what should each type of user be allowed to see or do?",
                "reason": "Access control shapes the entire data model and API security architecture.",
                "options": ["Single user / internal tool", "Admin + standard users", "Multi-role / multi-tenant"]
            },
            {
                "id": "sw_integrations",
                "title": "External systems, APIs, and data migration",
                "dimension": "functional_requirements",
                "critical": True,
                "patterns": ["integration", "api", "webhook", "stripe", "salesforce", "csv import", "migration", "legacy"],
                "question": "Must the software integrate with existing APIs/databases or migrate legacy data?",
                "simple_question": "Does this software need to connect to any other tools you already use or import old data?",
                "reason": "Third-party API quirks and data migrations are major risk drivers.",
                "options": ["Standalone system", "Integrate with 1-2 tools", "Data migration + multiple integrations"]
            },
            {
                "id": "sw_deployment",
                "title": "Hosting environment, source ownership, and handover",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["aws", "azure", "gcp", "docker", "on-premise", "github", "source code", "ci/cd"],
                "question": "Where will the software be deployed and what repository/documentation handover is expected?",
                "simple_question": "Where should the software run (cloud or your own servers) and how should the code be handed over?",
                "reason": "Infrastructure and DevOps effort varies sharply by target environment.",
                "options": ["Managed cloud (Render/Vercel/Railway)", "AWS/GCP/Azure + Docker", "On-premise server", "Need recommendation"]
            },
            {
                "id": "sw_timeline",
                "title": "Milestone dates and MVP target",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "milestone", "mvp", "weeks", "months", "by "],
                "question": "What is the target date for an MVP demo and production release?",
                "simple_question": "When do you need a working first version and final launch?",
                "reason": "Enables phased delivery and realistic engineering estimation.",
                "options": ["2-4 weeks (MVP)", "1-3 months", "Phased roadmap"]
            },
            {
                "id": "sw_budget",
                "title": "Engineering budget",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "rs"],
                "question": "What is the budget envelope for initial development and post-launch support?",
                "simple_question": "What budget range is allocated for building this software?",
                "reason": "Guides build-vs-buy and architectural trade-offs.",
                "options": ["$2,000 - $5,000", "$5,000 - $15,000", "$15,000+", "Need technical estimate"]
            },
            {
                "id": "sw_acceptance",
                "title": "Testing, performance, and acceptance criteria",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["tests", "acceptance", "sla", "uptime", "security", "gdpr", "hipaa", "sign-off"],
                "question": "What automated tests, security requirements, or acceptance scenarios define completion?",
                "simple_question": "What tests or checks must pass before you sign off on the software?",
                "reason": "Aligns quality engineering expectations upfront.",
                "options": ["Core workflow tests + UAT demo", "Full CI test suite + security checklist", "Compliance-specific requirements"]
            }
        ],
        "ambiguity_examples": ["scalable", "enterprise-grade", "secure", "fast", "seamless", "smart", "automated", "asap"],
        "common_contradictions": ["Requiring strict offline/on-prem isolation while mandating cloud SaaS APIs"],
        "acceptance_guidance": ["Passing automated test suite, documented API & deployment guide, clean repository handover"],
        "typical_dependencies": ["Third-party API credentials required before integration testing"]
    },
    "ai_ml_projects": {
        "category": "ai_ml_projects",
        "label": "AI / ML Projects",
        "keywords": ["ai", "machine learning", "llm", "rag", "chatbot", "agent", "nlp", "computer vision", "ocr", "prediction", "classification", "fine-tune", "embeddings", "vector"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "ai_data",
                "title": "Training/knowledge data availability and privacy",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["dataset", "data", "documents", "pdf", "pii", "gdpr", "confidential", "labeled", "training data"],
                "question": "What source data or labelled datasets are available, and are there privacy/residency restrictions on external LLM APIs?",
                "simple_question": "Do you already have the documents or data the AI should use, and is any of it private or sensitive?",
                "reason": "Data availability and privacy rules determine whether hosted APIs or self-hosted models are permitted.",
                "options": ["Clean data ready, hosted LLM OK", "Sensitive data — private/local model needed", "Need dataset creation too"]
            },
            {
                "id": "ai_eval",
                "title": "Evaluation metrics and human-in-the-loop fallback",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["accuracy", "precision", "recall", "hallucination", "evaluation", "human review", "latency", "benchmark"],
                "question": "How will AI output quality be evaluated, and what happens when the model is uncertain or wrong?",
                "simple_question": "How accurate does the AI need to be, and should a human review uncertain answers?",
                "reason": "Prevents unrealistic '100% accuracy' expectations and defines safe fallback UX.",
                "options": ["Human-in-the-loop review required", "Benchmark against labeled test set", "Best-effort assistant with citations"]
            },
            {
                "id": "ai_inference_cost",
                "title": "Model API costs and usage volume",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "api cost", "tokens", "gpu", "openai", "gemini", "ollama", "$", "usd"],
                "question": "Who pays ongoing LLM/GPU inference costs and what is the expected monthly request volume?",
                "simple_question": "Roughly how many users or requests do you expect per month, and what is your budget for AI API usage?",
                "reason": "Ongoing token or GPU costs can exceed build costs if unbudgeted.",
                "options": ["Low volume (<5k/mo)", "Medium volume (5k-50k/mo)", "High volume / local hosting preferred"]
            },
            {
                "id": "ai_timeline",
                "title": "Prototype vs production timeline",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "poc", "prototype", "production", "weeks", "by "],
                "question": "When is the target date for an evaluated prototype versus production deployment?",
                "simple_question": "When do you need a working demo versus a finished live version?",
                "reason": "AI projects require dedicated iteration time for evaluation and error analysis.",
                "options": ["2 weeks (evaluated prototype)", "4-8 weeks (production)", "Phased"]
            }
        ],
        "ambiguity_examples": ["accurate", "intelligent", "human-like", "autonomous", "100% accurate", "smart", "asap"],
        "common_contradictions": ["Zero external API data sharing combined with mandatory proprietary cloud LLM"],
        "acceptance_guidance": ["Measured performance on held-out test set, hallucination/citation guardrails verified, explicit failure handling"],
        "typical_dependencies": ["Sample documents and ground-truth examples required before evaluation"]
    },
    "custom_projects": {
        "category": "custom_projects",
        "label": "Custom Project",
        "keywords": ["custom", "project", "consulting", "workshop", "strategy", "audit", "research", "service"],
        "common_dimensions": ["project_objectives", "functional_requirements", "deliverables_acceptance", "constraints_responsibilities", "timeline", "budget", "design_preferences"],
        "important_decisions": [
            {
                "id": "cust_deliverables",
                "title": "Exact list of final deliverables",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["deliverable", "output", "report", "files", "handover"],
                "question": "What exact tangible deliverables should be handed over at completion?",
                "simple_question": "What specific files, results, or outputs do you expect to receive at the end?",
                "reason": "Defines clear boundaries of completion.",
                "options": ["Written report / document", "Working digital asset", "Live session / workshop", "Other"]
            },
            {
                "id": "cust_responsibilities",
                "title": "Customer vs freelancer responsibilities",
                "dimension": "constraints_responsibilities",
                "critical": True,
                "patterns": ["responsible", "provide", "supply", "owner", "access"],
                "question": "What inputs, access, or decisions will the customer supply before work starts?",
                "simple_question": "What materials or information will you provide to get started?",
                "reason": "Prevents blocked execution.",
                "options": ["Customer supplies source material", "Freelancer handles end-to-end", "Joint collaboration"]
            },
            {
                "id": "cust_deadline",
                "title": "Target completion date",
                "dimension": "timeline",
                "critical": True,
                "patterns": ["deadline", "by ", "date", "weeks", "days"],
                "question": "What is the exact target completion date and key review milestones?",
                "simple_question": "By what date do you need this finished?",
                "reason": "Establishes realistic scheduling.",
                "options": ["Within 1-2 weeks", "Within 1 month", "Flexible"]
            },
            {
                "id": "cust_budget",
                "title": "Approved budget",
                "dimension": "budget",
                "critical": True,
                "patterns": ["budget", "$", "usd", "inr", "rs"],
                "question": "What is the approved budget range for this engagement?",
                "simple_question": "What budget range do you have in mind?",
                "reason": "Aligns depth of effort.",
                "options": ["Fixed fee", "Hourly", "Need quote"]
            },
            {
                "id": "cust_acceptance",
                "title": "Acceptance criteria",
                "dimension": "deliverables_acceptance",
                "critical": True,
                "patterns": ["acceptance", "sign-off", "definition of done", "criteria"],
                "question": "How will both parties confirm that the deliverables meet expectations?",
                "simple_question": "How will we know the project is complete and ready to sign off?",
                "reason": "Prevents ambiguity at handover.",
                "options": ["Review meeting sign-off", "Written checklist approval", "Agreed revision rounds"]
            }
        ],
        "ambiguity_examples": ["good quality", "professional", "fast", "asap", "best", "modern", "simple"],
        "common_contradictions": ["Conflicting timelines or mutually exclusive scope statements"],
        "acceptance_guidance": ["Deliverables verified against agreed checklist with explicit sign-off"],
        "typical_dependencies": ["Required client inputs delivered before execution phase"]
    }
}


def main() -> None:
    for slug, payload in CATEGORIES.items():
        path = KB_DIR / f"{slug}.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(CATEGORIES)} curated knowledge base files to {KB_DIR}")


if __name__ == "__main__":
    main()
