# TikTok posting console (for the Direct Post app review)

Page: https://teetimetjc.github.io/nobrick/post.html (nobrick repo: post.html, post-config.js, callback.html forwards
state=post-* logins). Backend: console/worker.js on Cloudflare Workers (free), deployed by the workflow
"TikTok posting console (deploy backend)". It holds the TikTok client secret and proxies 5 calls (token exchange,
creator_info, video init, upload, status). Nothing is stored server-side.

Follows TikTok's Content Sharing Guidelines: creator nickname/avatar shown, privacy picked by the user from
creator_info (no default), comment/duet/stitch off by default and greyed out when the creator disabled them, max
duration check, commercial content disclosure (Your brand / Branded content, labels, branded can't be Only me),
Music Usage Confirmation / Branded Content Policy consent line, preview, processing status after posting.

## One-time setup (Trevor)
1. Cloudflare: free account -> My Profile -> API Tokens -> Create Token -> template "Edit Cloudflare Workers".
   Copy the token + the Account ID (Workers & Pages overview, right side).
2. GitHub brickbreaker -> Settings -> Secrets -> Actions: add CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID.
3. Run the deploy workflow; Claude puts the printed workers.dev URL into nobrick/post-config.js (WORKER).
4. TikTok developer portal (sandbox app first): add product "Content Posting API" with Direct Post on, scope
   video.publish; add your account as a sandbox target user. Test a post on the page (sandbox = Only me).
5. Production: create/submit the Production app with the same settings, website https://teetimetjc.github.io/nobrick/,
   redirect URI .../callback.html, products Login Kit + Content Posting API (Direct Post), scopes user.info.basic +
   video.publish, and the demo video below. After approval: Claude swaps CLIENT_KEY + GitHub secrets to Production and
   switches the pipeline from inbox drafts to Direct Post.

## Demo video script (screen-record on the phone or computer, ~2 min, no talking needed)
1. Open https://teetimetjc.github.io/nobrick/ (show the home page, scroll to Privacy Policy / Terms).
2. Open post.html -> tap "Continue with TikTok" -> TikTok login/approve screen showing the permissions -> Authorize.
3. Back on the page: point at your avatar + name ("Posting to this TikTok account").
4. Choose a brick-breaker video -> it plays in the preview. Type a caption.
5. Open "Who can view this video" (show it starts empty, show the options) -> pick one.
6. Tap the Comment / Duet / Stitch switches on and off.
7. Turn on "Disclose video content" -> tick "Your brand" (label text appears) -> tick "Branded content" (text changes
   to Paid partnership, Only me becomes unavailable) -> turn disclosure off again.
8. Show the consent line, tap "Post to TikTok", wait for "Posted!".
9. Open the TikTok app and show the new video on the profile.
In the review form, explain: "NoBrick Autopost renders our own brick-breaker videos and posts them to our own TikTok
account. The operator connects the account with Login Kit and posts through the page shown in the video."
