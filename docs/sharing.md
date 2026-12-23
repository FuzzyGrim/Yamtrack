# Sharing with friends

A profile is private until you turn that off in **Settings, Account**. Then `/u/<name>/` shows what you allow, and nothing you marked private.

On the public page you can have a short bio, links, favourites, a "start here" row, your latest reviews, a random pick and a wishlist where visitors claim a gift without you seeing which. Open a title on your own public page to copy a rating link for a guest without an account; their scores are listed under **Guest ratings**.

For people with accounts on your server: send a friend request from **Social**, then use shared plans, comments, the taste comparison and "watch together". See [Your ledger](ledger.md#friends-plans-and-comments).

To keep a copy of your public site as plain files:

```bash
docker exec medialedger python manage.py export_public <username> --out /medialedger/db/export
```
